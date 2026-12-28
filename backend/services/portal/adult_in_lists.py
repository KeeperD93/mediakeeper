"""The adult titles of the lists, kept out of sight of whoever hides these titles.

A list holds thousands of titles and shows them without asking TMDB: what it said of each is
kept in ``adult_signals``, asked as the title comes in, then again by the hourly pass. That pass
also asks about the lists from before. A title nobody asked about yet is shown.

Nothing leaves a list for that: whoever shows these titles again finds them where they were.
"""
import asyncio
import logging
from collections.abc import Collection
from contextlib import suppress
from datetime import UTC, datetime, timedelta
from itertools import batched
from time import monotonic
from typing import Final

from sqlalchemy import (
    ColumnElement,
    and_,
    delete,
    exists,
    not_,
    or_,
    select,
    true,
    tuple_,
)
from sqlalchemy.ext.asyncio import AsyncSession

from constants.adult_marks import MARK_CONFIRMED
from core.database import insert_into, release_connection
from models.portal.adult_mark import AdultMark, AdultSignal
from models.portal.profile import UserProfile
from models.portal.social import UserListHistory, UserListItem
from services.portal.admin_settings import HIDE_GENRELESS_SETTING, get_portal_flag
from services.portal.adult_filter import has_adult_keyword, is_adult_item
from services.settings import get_portal_default_language
from services.tmdb import (
    TmdbUnavailable,
    TmdbUnknownTitle,
    _get_tmdb_key,
    get_adult_signals,
    tmdb_language,
)

logger = logging.getLogger("mediakeeper.portal.adult_in_lists")

# TMDB corrects its pages. A title without genre is often one just announced: it hides the time it gets one.
ASK_AGAIN_AFTER: Final = timedelta(days=7)
ASK_GENRELESS_AGAIN_AFTER: Final = timedelta(days=1)
# A few thousand titles of a TMDB that answers well. The next reading of the libraries waits behind it.
PASS_SECONDS: Final = 300
# At once, and for how long at most, as titles come in. Of those somebody adds, the hourly pass asks about the rest.
MAX_TITLES_COMING_IN: Final = 20
ADDING_WAIT_SECONDS: Final = 3.0
# As many in a row without an answer and TMDB is down: the next pass goes on.
_SILENCES_BEFORE_STOPPING: Final = 5
_NOTHING_SAID: Final = {"is_adult": False, "genreless": False}

# A title and its kind: a film and a series can carry the same number.
type _TitleKey = tuple[int, str]

# The ones TMDB did not answer about the last time, the latest at the end. They are asked last, in that order:
# five it always refuses would stop every pass, and keep the others waiting behind them.
_unanswered: dict[_TitleKey, None] = {}


async def adult_titles(db: AsyncSession, titles: type[UserListItem | UserListHistory]) -> ColumnElement[bool]:
    """Of these rows, the ones the catalog would hide: confirmed by hand, or caught by the same nets."""
    caught = AdultSignal.is_adult
    if await get_portal_flag(db, HIDE_GENRELESS_SETTING):
        caught = or_(caught, AdultSignal.genreless)
    return or_(
        exists().where(
            AdultMark.tmdb_id == titles.tmdb_id, AdultMark.media_type == titles.media_type, AdultMark.status == MARK_CONFIRMED,
        ),
        exists().where(AdultSignal.tmdb_id == titles.tmdb_id, AdultSignal.media_type == titles.media_type, caught),
    )


async def shown_to(
    db: AsyncSession, user_id: int, titles: type[UserListItem | UserListHistory] = UserListItem,
) -> ColumnElement[bool]:
    """Of these rows, the ones this member sees, whoever the list belongs to."""
    if await who_shows_adult(db, [user_id]):
        return true()
    return not_(await adult_titles(db, titles))


async def who_shows_adult(db: AsyncSession, user_ids: Collection[int]) -> set[int]:
    """Of these members, the ones who chose to see adult titles. Hidden is the default."""
    return set(await db.scalars(
        select(UserProfile.user_id).where(UserProfile.user_id.in_(user_ids), UserProfile.hide_adult.is_(False))
    ))


async def ask_as_they_come_in(db: AsyncSession, titles: list[_TitleKey]) -> None:
    """Before titles enter a list, or are told of. Nothing may be locked nor waiting to be saved: this commits."""
    known = {
        (row.tmdb_id, row.media_type) for row in await db.execute(
            select(AdultSignal.tmdb_id, AdultSignal.media_type)
            .where(tuple_(AdultSignal.tmdb_id, AdultSignal.media_type).in_(titles))
        )
    }
    new = [title for title in dict.fromkeys(titles) if title not in known][:MAX_TITLES_COMING_IN]
    if not new or not (language := await _language_to_ask_in(db)):
        return
    said: dict[_TitleKey, dict | None] = {}

    async def one(title: _TitleKey) -> None:
        with suppress(TmdbUnavailable):
            said[title] = await _read(title, language)

    with suppress(TimeoutError):
        async with asyncio.timeout(ADDING_WAIT_SECONDS):
            await asyncio.gather(*map(one, new))
    await _keep(db, said, language)


async def ask_about_listed(db: AsyncSession, titles: Collection[_TitleKey]) -> None:
    """The same, for all the ones of these titles that some list holds: nobody waits behind it."""
    listed = (await db.execute(
        select(UserListItem.tmdb_id, UserListItem.media_type).distinct()
        .where(tuple_(UserListItem.tmdb_id, UserListItem.media_type).in_(titles))
    )).all()
    for some in batched(listed, MAX_TITLES_COMING_IN, strict=False):
        await ask_as_they_come_in(db, [(row.tmdb_id, row.media_type) for row in some])


async def ask_about_listed_titles(db: AsyncSession) -> None:
    """The hourly pass: the titles never asked about, then the ones asked about the longest ago, one after
    the other. The history of a list still names the ones taken out. What no list names any more is forgotten."""
    if not (language := await _language_to_ask_in(db)):
        return
    now = datetime.now(UTC)
    old = AdultSignal.asked_at < now - ASK_AGAIN_AFTER
    listed = select(UserListItem.tmdb_id, UserListItem.media_type).union(
        select(UserListHistory.tmdb_id, UserListHistory.media_type)
        .where(UserListHistory.tmdb_id.is_not(None), UserListHistory.media_type.is_not(None))
    ).subquery()
    await db.execute(delete(AdultSignal).where(old, not_(exists().where(
        listed.c.tmdb_id == AdultSignal.tmdb_id, listed.c.media_type == AdultSignal.media_type,
    ))))
    rows = await db.execute(
        select(listed.c.tmdb_id, listed.c.media_type)
        .outerjoin(AdultSignal, and_(AdultSignal.tmdb_id == listed.c.tmdb_id, AdultSignal.media_type == listed.c.media_type))
        .where(or_(
            AdultSignal.asked_at.is_(None), old, AdultSignal.asked_in != language,
            and_(AdultSignal.genreless, AdultSignal.asked_at < now - ASK_GENRELESS_AGAIN_AFTER),
        ))
        .order_by(AdultSignal.asked_at.asc().nulls_first(), listed.c.tmdb_id)
    )
    silent = {title: rank for rank, title in enumerate(_unanswered, 1)}
    due = sorted(((row.tmdb_id, row.media_type) for row in rows), key=lambda title: silent.get(title, 0))
    await release_connection(db)
    if not due:
        return
    asked = silences = 0
    begun = monotonic()
    for title in due:
        if monotonic() - begun > PASS_SECONDS:
            break
        try:
            said = await _read(title, language, patient=True)
        except TmdbUnavailable:
            _unanswered.pop(title, None)
            _unanswered[title] = None
            silences += 1
            if silences == _SILENCES_BEFORE_STOPPING:
                logger.warning("[ADULT_LISTS] stopped: TMDB did not answer about %d titles in a row", silences)
                break
            continue
        silences = 0
        _unanswered.pop(title, None)
        await _keep(db, {title: said}, language)
        asked += 1
    logger.info("[ADULT_LISTS] %d title(s) of the lists asked about, of %d due", asked, len(due))


async def _language_to_ask_in(db: AsyncSession) -> str | None:
    """The one the catalog shows its words in, unless a member picked another. ``None`` without a TMDB key:
    nothing can be asked then. Gives the connection back, for TMDB is asked next."""
    if not await _get_tmdb_key(db):
        await release_connection(db)
        return None
    language = tmdb_language(await get_portal_default_language(db))
    await release_connection(db)
    return language


async def _read(title: _TitleKey, language: str, *, patient: bool = False) -> dict[str, bool] | None:
    """``None``: TMDB has no such title. The key is in memory by now: several of these run at once, and one
    connection to the database cannot serve them all."""
    tmdb_id, media_type = title
    try:
        signals = await get_adult_signals(media_type, tmdb_id, strict=True, language=language, patient=patient)
    except TmdbUnknownTitle:
        return None
    if "genres" not in signals:
        raise TmdbUnavailable("no_tmdb_key")  # taken away meanwhile: nothing was asked
    return {
        # What an administrator confirms is read apart, or undoing it would change nothing.
        "is_adult": has_adult_keyword(signals["keyword_ids"]) or is_adult_item(signals, marked=frozenset(), hide_genreless=False),
        "genreless": not signals["genres"],
    }


async def _keep(db: AsyncSession, said: dict[_TitleKey, dict | None], language: str) -> None:
    """What TMDB said of each title. Of one it has no more, what was known stays true."""
    asked = {"asked_at": datetime.now(UTC), "asked_in": language}
    row = insert_into(db, AdultSignal)
    # Always in the same order: two members adding the same titles never wait for each other.
    for title in sorted(said):
        renewed = asked | (said[title] or {})
        await db.execute(
            row.values(tmdb_id=title[0], media_type=title[1], **(_NOTHING_SAID | renewed)).on_conflict_do_update(
                index_elements=[AdultSignal.tmdb_id, AdultSignal.media_type], set_=renewed,
            )
        )
    await db.commit()

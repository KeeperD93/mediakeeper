"""The adult titles of the lists, kept out of sight of whoever hides these titles.

A list holds thousands of titles and shows them without asking TMDB: what it said of each is
kept in ``adult_signals``, asked as the title comes in, then again by the hourly pass. That pass
also asks about the lists from before. A title nobody asked about yet is shown.

Nothing leaves a list for that: whoever shows these titles again finds them where they were.
"""
import asyncio
import logging
from collections.abc import Collection
from datetime import UTC, datetime, timedelta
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
from services.tmdb import (
    TmdbUnavailable,
    TmdbUnknownTitle,
    _get_tmdb_key,
    get_adult_signals,
)

logger = logging.getLogger("mediakeeper.portal.adult_in_lists")

# TMDB corrects its pages: a title is asked about again after this.
ASK_AGAIN_AFTER: Final = timedelta(days=7)
MAX_TITLES_PER_PASS: Final = 500
# At once, and for how long at most, while somebody adds titles. The hourly pass asks about the others.
MAX_TITLES_COMING_IN: Final = 20
ADDING_WAIT_SECONDS: Final = 3.0
_ASKED_AT_ONCE: Final = 8
_NOTHING_SAID: Final = {"is_adult": False, "genreless": False}

# A title and its kind: a film and a series can carry the same number.
type _TitleKey = tuple[int, str]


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
    """Before titles enter a list. Nothing may be locked nor waiting to be saved: this commits."""
    known = {
        (row.tmdb_id, row.media_type) for row in await db.execute(
            select(AdultSignal.tmdb_id, AdultSignal.media_type)
            .where(tuple_(AdultSignal.tmdb_id, AdultSignal.media_type).in_(titles))
        )
    }
    new = [title for title in dict.fromkeys(titles) if title not in known]
    await _ask(db, new[:MAX_TITLES_COMING_IN], within=ADDING_WAIT_SECONDS)


async def ask_about_listed_titles(db: AsyncSession) -> None:
    """The hourly pass: the titles never asked about, then the ones asked about the longest ago.
    The history of a list still names the ones taken out. What no list names any more is forgotten."""
    listed = select(UserListItem.tmdb_id, UserListItem.media_type).union(
        select(UserListHistory.tmdb_id, UserListHistory.media_type)
        .where(UserListHistory.tmdb_id.is_not(None), UserListHistory.media_type.is_not(None))
    ).subquery()
    old = AdultSignal.asked_at < datetime.now(UTC) - ASK_AGAIN_AFTER
    rows = await db.execute(
        select(listed.c.tmdb_id, listed.c.media_type)
        .outerjoin(AdultSignal, and_(AdultSignal.tmdb_id == listed.c.tmdb_id, AdultSignal.media_type == listed.c.media_type))
        .where(or_(AdultSignal.asked_at.is_(None), old))
        .order_by(AdultSignal.asked_at.asc().nulls_first(), listed.c.tmdb_id)
        .limit(MAX_TITLES_PER_PASS)
    )
    due = [(row.tmdb_id, row.media_type) for row in rows]
    await db.execute(delete(AdultSignal).where(old, not_(exists().where(
        listed.c.tmdb_id == AdultSignal.tmdb_id, listed.c.media_type == AdultSignal.media_type,
    ))))
    asked = await _ask(db, due)
    await db.commit()
    if due:
        logger.info("[ADULT_LISTS] %d title(s) of the lists asked about, of %d due", asked, len(due))


async def _ask(db: AsyncSession, titles: Collection[_TitleKey], *, within: float | None = None) -> int:
    """Ask TMDB about these titles and keep what it says. The first silence stops the lot, and
    ``within`` seconds too: what was answered by then is kept. Returns how many were."""
    # Without a key, no answer would mean that nothing is adult.
    if not titles or not await _get_tmdb_key(db):
        return 0
    await release_connection(db)
    said: dict[_TitleKey, dict | None] = {}
    turn = asyncio.Semaphore(_ASKED_AT_ONCE)

    async def one(title: _TitleKey) -> None:
        async with turn:
            said[title] = await _read(db, title)

    try:
        async with asyncio.timeout(within), asyncio.TaskGroup() as group:
            for title in titles:
                group.create_task(one(title))
    except* (TmdbUnavailable, TimeoutError):
        logger.warning("[ADULT_LISTS] TMDB did not answer about %d title(s) of the lists", len(titles) - len(said))
    # Of a title gone from TMDB, what was known stays true.
    await _keep(db, {title: signal for title, signal in said.items() if signal}, ("is_adult", "genreless", "asked_at"))
    await _keep(db, {title: _NOTHING_SAID for title, signal in said.items() if not signal}, ("asked_at",))
    return len(said)


async def _keep(db: AsyncSession, said: dict[_TitleKey, dict], renewed: tuple[str, ...]) -> None:
    """``renewed``: what changes of a title already known."""
    if not said:
        return
    asked_at = datetime.now(UTC)
    row = insert_into(db, AdultSignal)
    # Always in the same order: two members adding the same titles never wait for each other.
    await db.execute(
        row.on_conflict_do_update(
            index_elements=[AdultSignal.tmdb_id, AdultSignal.media_type], set_={name: row.excluded[name] for name in renewed},
        ),
        [{"tmdb_id": key[0], "media_type": key[1], "asked_at": asked_at, **said[key]} for key in sorted(said)],
    )
    await db.commit()


async def _read(db: AsyncSession, title: _TitleKey) -> dict[str, bool] | None:
    """``None``: TMDB has no such title."""
    tmdb_id, media_type = title
    try:
        signals = await get_adult_signals(media_type, tmdb_id, db, strict=True)
    except TmdbUnknownTitle:
        return None
    return {
        # What an administrator confirms is read apart, or undoing it would change nothing.
        "is_adult": has_adult_keyword(signals["keyword_ids"]) or is_adult_item(signals, marked=frozenset(), hide_genreless=False),
        "genreless": not signals["genres"],
    }

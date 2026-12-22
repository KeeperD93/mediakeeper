"""The titles a locked screen must not show: the name a member gave an event announced to
everybody, and anything adult. The message goes out without; the bell keeps them.
"""
import asyncio
from collections.abc import Iterable, Mapping
from contextlib import suppress

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.push import TITLES_CHECK_SECONDS
from constants.tmdb_media import TMDB_MEDIA_MOVIE, TMDB_MEDIA_TV
from core.database import release_connection
from models.portal.event import MKEvent
from services.portal.adult_filter import (
    MarkedTitles,
    has_adult_keyword,
    has_adult_wording,
    is_adult_item,
)
from services.portal.adult_marks_cache import confirmed_marks
from services.tmdb import TmdbUnavailable, get_adult_signals

# A title and its kind on TMDB. The library does not know the number of every one.
type _TitleKey = tuple[int | None, str]


async def secret_titles(db: AsyncSession, payloads: list[dict]) -> list[bool]:
    """For each bell payload, whether its title must stay off the devices.

    Whatever cannot be checked counts as secret: the message says a little less, and
    the bell says it all.
    """
    events = await _events_named_in(db, payloads)
    media = [_media_of(payload, events) for payload in payloads]
    adult = await _adult_among(db, set().union(*media))
    return [
        has_adult_wording(payload.get("title"))
        or not adult.isdisjoint(titles)
        or ("event_id" in payload and events.get(payload["event_id"]) is None)
        for payload, titles in zip(payloads, media, strict=True)
    ]


async def _events_named_in(
    db: AsyncSession, payloads: Iterable[dict],
) -> Mapping[int, list[dict] | None]:
    """What each private event shows, by event. A public one holds ``None``."""
    named = {payload["event_id"] for payload in payloads if "event_id" in payload}
    if not named:
        return {}
    rows = await db.execute(
        select(MKEvent.id, MKEvent.kind, MKEvent.tmdb_ids).where(MKEvent.id.in_(named))
    )
    return {row.id: row.tmdb_ids if row.kind == "private" else None for row in rows}


def _media_of(payload: dict, events: Mapping[int, list[dict] | None]) -> set[_TitleKey]:
    about = events.get(payload["event_id"]) if "event_id" in payload else [payload]
    # A ticket names a series by the part of it that is broken, a season or an episode,
    # and "other" when it is about no title at all.
    return {
        (item.get("tmdb_id"), TMDB_MEDIA_MOVIE if item.get("media_type") == "movie" else TMDB_MEDIA_TV)
        for item in about or [] if item and item.get("media_type") != "other"
    }


async def _adult_among(db: AsyncSession, titles: set[_TitleKey]) -> set[_TitleKey]:
    """Those marked by hand, and those TMDB gives as adult. A member may ask for the
    latter where the administrator allows it, and nothing keeps track of it."""
    if not titles:
        return set()
    marked = await confirmed_marks(db)
    # Without its number, nobody can tell.
    adult = {title for title in titles if title in marked or not title[0]}
    unknown = titles - adult
    # One failure is enough too: the others would each meet the same silence.
    with suppress(TimeoutError, TmdbUnavailable):
        async with asyncio.timeout(TITLES_CHECK_SECONDS):
            for title in titles - adult:
                if await _is_adult_on_tmdb(db, title, marked):
                    adult.add(title)
                unknown.discard(title)
    return adult | unknown


async def _is_adult_on_tmdb(db: AsyncSession, title: _TitleKey, marked: MarkedTitles) -> bool:
    tmdb_id, media_type = title
    await release_connection(db)
    signals = await get_adult_signals(media_type, tmdb_id, db, strict=True)
    return has_adult_keyword(signals["keyword_ids"]) or is_adult_item(
        signals, marked=marked, hide_genreless=False,
    )

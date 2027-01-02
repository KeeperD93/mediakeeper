"""Upsert and lookups for the emby_tmdb_index table."""
import logging
from datetime import datetime
from typing import NamedTuple

from sqlalchemy import select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified

from models.portal.emby_tmdb_index import EmbyTmdbIndex

logger = logging.getLogger("mediakeeper.portal.emby_index")

# As many as one statement reads and writes together.
_TOGETHER = 500

# What is only true of the title of this number.
_ABOUT_THE_TITLE = (
    "production_year", "date_created", "original_language", "collection_id", "genre_ids", "christmas", "runtime_minutes", "enriched_at",
)


class FoundTitle(NamedTuple):
    """A title of the media server, under the names of ``EmbyTmdbIndex``."""

    emby_item_id: str
    tmdb_id: int
    media_type: str
    title: str
    production_year: int | None = None
    date_created: datetime | None = None


async def record_titles(db: AsyncSession, titles: list[FoundTitle]) -> int:
    """Insert or update the entry of each title. Returns how many the database refused, told in the log."""
    refused = 0
    for start in range(0, len(titles), _TOGETHER):
        refused += await _record(db, titles[start:start + _TOGETHER])
    return refused


async def _record(db: AsyncSession, titles: list[FoundTitle]) -> int:
    """All together. Refused, they are cut in two until the one at fault is alone: it keeps none of the others out."""
    try:
        async with db.begin_nested():
            known = {entry.emby_item_id: entry for entry in await db.scalars(
                select(EmbyTmdbIndex).where(EmbyTmdbIndex.emby_item_id.in_([found.emby_item_id for found in titles]))
            )}
            for found in titles:
                _write(db, known.get(found.emby_item_id), found)
        return 0
    except DBAPIError as error:
        if error.connection_invalidated:
            raise
        if len(titles) == 1:
            logger.warning(
                "[EMBY_INDEX] '%s' (%s) is left out, the database refuses it: %s",
                titles[0].title, titles[0].emby_item_id, type(error.orig).__name__,
            )
            return 1
    half = len(titles) // 2
    return await _record(db, titles[:half]) + await _record(db, titles[half:])


def _write(db: AsyncSession, entry: EmbyTmdbIndex | None, found: FoundTitle) -> None:
    """A row only copies what the media server and TMDB say, nobody types anything in it. The year
    follows the media server, unless it gives none; the date is the first one it gave."""
    if entry:
        if (entry.tmdb_id, entry.media_type) != (found.tmdb_id, found.media_type):
            # Identified again, or an id a server installed again gave to another title: nothing
            # that was known is about this one.
            for field in _ABOUT_THE_TITLE:
                setattr(entry, field, None)
                # Written even when read empty: TMDB can have answered about the former title since.
                flag_modified(entry, field)
        entry.tmdb_id = found.tmdb_id
        entry.media_type = found.media_type
        entry.title = found.title
        if found.production_year is not None:
            entry.production_year = found.production_year
        if entry.date_created is None:
            entry.date_created = found.date_created
        # No manual ``updated_at`` bump: the column's ``onupdate`` fires only on
        # a real change (re-assigning identical values is a flush no-op), so an
        # unchanged item writes zero rows — lets the sync run every few minutes.
    else:
        db.add(EmbyTmdbIndex(**found._asdict()))


async def is_available_on_emby(
    db: AsyncSession, tmdb_id: int, media_type: str
) -> bool:
    """Check if a TMDB item is available in the Emby library.

    ``.limit(1)`` guards against the rare case where the same TMDB id
    has multiple index rows (re-import in flight) — without it,
    ``scalar_one_or_none`` would raise MultipleResultsFound.
    """
    result = await db.execute(
        select(EmbyTmdbIndex.id).where(
            EmbyTmdbIndex.tmdb_id == tmdb_id,
            EmbyTmdbIndex.media_type == media_type,
        ).limit(1)
    )
    return result.scalar_one_or_none() is not None


async def get_emby_item_by_tmdb(
    db: AsyncSession, tmdb_id: int, media_type: str
) -> dict | None:
    """Get the Emby item ID for a TMDB ID. Same dup-tolerance as above."""
    result = await db.execute(
        select(EmbyTmdbIndex).where(
            EmbyTmdbIndex.tmdb_id == tmdb_id,
            EmbyTmdbIndex.media_type == media_type,
        ).limit(1)
    )
    entry = result.scalar_one_or_none()
    if not entry:
        return None
    return {
        "emby_item_id": entry.emby_item_id,
        "tmdb_id": entry.tmdb_id,
        "media_type": entry.media_type,
        "title": entry.title,
    }

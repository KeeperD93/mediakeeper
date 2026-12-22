"""Titles that left the library: out of the index, and remembered apart when somebody watched them."""
from datetime import UTC, datetime

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.portal.emby_tmdb_index import EmbyTmdbIndex
from models.portal.removed_title import RemovedTitle
from services.portal.played_ids import played_ids

# Rows deleted at once, to stay clear of the limits on a SQL IN clause.
_CHUNK = 500
_KEPT = (
    "tmdb_id", "media_type", "title", "production_year", "original_language",
    "collection_id", "enriched_at", "date_created",
)


async def purge_removed(db: AsyncSession, media_type: str, seen: set[str]) -> int:
    """Drop the rows of ``media_type`` whose item is not in ``seen``, the whole library.

    A row left behind by a title imported again would fake a "partial" availability.
    """
    rows = (await db.execute(
        select(EmbyTmdbIndex.id, EmbyTmdbIndex.emby_item_id).where(EmbyTmdbIndex.media_type == media_type)
    )).all()
    gone = [row.id for row in rows if row.emby_item_id not in seen]
    for start in range(0, len(gone), _CHUNK):
        chunk = gone[start:start + _CHUNK]
        await _remember_watched(db, chunk)
        await db.execute(delete(EmbyTmdbIndex).where(EmbyTmdbIndex.id.in_(chunk)))
    return len(gone)


async def _remember_watched(db: AsyncSession, index_ids: list[int]) -> None:
    """Keep what the index knows of the titles a play is about: nothing else holds it."""
    titles = (await db.execute(
        select(EmbyTmdbIndex).where(
            EmbyTmdbIndex.id.in_(index_ids), EmbyTmdbIndex.emby_item_id.in_(select(played_ids().c.item_id)),
        )
    )).scalars().all()
    known = {title.emby_item_id: title for title in (await db.execute(
        select(RemovedTitle).where(RemovedTitle.emby_item_id.in_([title.emby_item_id for title in titles]))
    )).scalars()}
    for title in titles:
        removed = known.get(title.emby_item_id)
        if removed is None:
            removed = RemovedTitle(emby_item_id=title.emby_item_id)
            db.add(removed)
        removed.removed_at = datetime.now(UTC)
        # Removed twice, a title may leave less known of it than the first time.
        same_title = removed.tmdb_id == title.tmdb_id
        for field in _KEPT:
            value = getattr(title, field)
            if value is not None or not same_title:
                setattr(removed, field, value)
    await db.flush()

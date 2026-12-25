"""Titles that left the library: out of the index, and remembered apart when somebody watched them,
until they come back."""
import logging
from datetime import UTC, datetime

from sqlalchemy import and_, delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from models.portal.emby_tmdb_index import EmbyTmdbIndex
from models.portal.removed_title import RemovedTitle
from services.portal.played_ids import played_ids

logger = logging.getLogger("mediakeeper.portal.emby_index")

# Rows deleted at once, to stay clear of the limits on a SQL IN clause.
_CHUNK = 500
_KEPT = (
    "tmdb_id", "media_type", "title", "production_year", "original_language",
    "collection_id", "genre_ids", "christmas", "enriched_at", "date_created",
)


async def purge_removed(db: AsyncSession, media_type: str, seen: set[str]) -> int:
    """Drop the rows of ``media_type`` whose item is not in ``seen``, the whole library.

    A row left behind by a title imported again would fake a "partial" availability.
    """
    rows = (await db.execute(
        select(EmbyTmdbIndex.id, EmbyTmdbIndex.emby_item_id)
        # Two scans at once go through the titles in one order, or each could wait for the other.
        .where(EmbyTmdbIndex.media_type == media_type).order_by(EmbyTmdbIndex.id)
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
        ).order_by(EmbyTmdbIndex.id)
    )).scalars().all()
    known = {title.emby_item_id: title for title in (await db.execute(
        select(RemovedTitle).where(RemovedTitle.emby_item_id.in_([title.emby_item_id for title in titles]))
    )).scalars()}
    for title in titles:
        kept = {field: getattr(title, field) for field in _KEPT}
        if removed := known.get(title.emby_item_id):
            removed.removed_at = datetime.now(UTC)
            # Removed twice, a title may leave less known of it than the first time.
            same_title = (removed.tmdb_id, removed.media_type) == (title.tmdb_id, title.media_type)
            for field, value in kept.items():
                if value is not None or not same_title:
                    setattr(removed, field, value)
            continue
        try:
            async with db.begin_nested():
                db.add(RemovedTitle(emby_item_id=title.emby_item_id, **kept))
        except IntegrityError:
            logger.debug("[EMBY_INDEX] %s was kept by another scan meanwhile", title.emby_item_id)
    await db.flush()


async def recall_returned(db: AsyncSession) -> None:
    """Give a title back in the library what was kept of it, unless it is identified as another one.

    TMDB is not asked again, and nothing remembers as removed what is there.
    """
    returned = (await db.execute(
        select(EmbyTmdbIndex, RemovedTitle)
        .join(RemovedTitle, and_(
            RemovedTitle.emby_item_id == EmbyTmdbIndex.emby_item_id,
            RemovedTitle.tmdb_id == EmbyTmdbIndex.tmdb_id,
            RemovedTitle.media_type == EmbyTmdbIndex.media_type,
        ))
        .execution_options(populate_existing=True)
    )).all()
    for title, kept in returned:
        if title.original_language is None:
            title.original_language = kept.original_language
        if title.production_year is None:
            title.production_year = kept.production_year
        if title.enriched_at is None:
            for field in ("collection_id", "genre_ids", "christmas", "enriched_at"):
                setattr(title, field, getattr(kept, field))
    back = [kept.id for _, kept in returned]
    for start in range(0, len(back), _CHUNK):
        await db.execute(delete(RemovedTitle).where(RemovedTitle.id.in_(back[start:start + _CHUNK])))

"""What TMDB adds to the index: the original language and, for a film, its collection.

Asked title by title, a few at each full scan, so a fresh install does not blast hundreds of
requests at TMDB on the first crawl. The titles somebody watched come first: they are the ones
the trophies read. ``enriched_at`` says that TMDB answered, whatever it had to say, so a film
of no collection is not asked about again.
"""
import logging
from datetime import UTC, datetime

from sqlalchemy import ColumnElement, Row, desc, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute

from core.http_client import get_external_client
from models.playback_stats import PlaybackSession
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from models.portal.removed_title import RemovedTitle
from services.tmdb import TMDB_BASE, _tmdb_headers_sync

logger = logging.getLogger("mediakeeper.portal.emby_index")

MAX_TMDB_FETCHES_PER_SYNC = 250
# Short: a slow TMDB must not stall the whole sync.
_TMDB_TIMEOUT_SECONDS = 5.0


def watched(emby_item_id: InstrumentedAttribute[str]) -> ColumnElement[bool]:
    """Whether a play is about this title, or about an episode of it."""
    return or_(
        emby_item_id.in_(select(PlaybackSession.item_id)),
        emby_item_id.in_(select(PlaybackSession.series_id).where(PlaybackSession.series_id.is_not(None))),
    )


async def _ask_tmdb(tmdb_key: str, tmdb_id: int, media_type: str) -> dict | None:
    """What TMDB says of a title, empty for one it does not know; ``None`` when it did not answer.

    No ``language`` in the question: the neutral ``original_language`` is what is wanted.
    """
    try:
        res = await get_external_client().get(
            f"{TMDB_BASE}/{media_type}/{tmdb_id}",
            headers=_tmdb_headers_sync(tmdb_key), timeout=_TMDB_TIMEOUT_SECONDS,
        )
        if res.status_code == 200:
            return res.json() or {}
        if res.status_code == 404:
            return {}
        logger.warning("[EMBY_INDEX] TMDB answered %s for %s/%s", res.status_code, media_type, tmdb_id)
    except Exception as e:
        logger.warning("[EMBY_INDEX] TMDB did not answer for %s/%s: %r", media_type, tmdb_id, e)
    return None


async def _waiting(db: AsyncSession, model: type[EmbyTmdbIndex | RemovedTitle]) -> list[Row]:
    return (await db.execute(
        select(model.id, model.tmdb_id, model.media_type, watched(model.emby_item_id).label("watched"))
        .where(model.enriched_at.is_(None))
        # Then those whose language is missing: a trophy already reads it.
        .order_by(desc("watched"), model.original_language.is_not(None), model.id)
    )).all()


async def enrich_index(db: AsyncSession, tmdb_key: str) -> dict[str, int]:
    """Ask TMDB about the next titles, and count those left for the next scans. The caller commits."""
    # A watched title can leave the library before its turn comes.
    waiting = [(model, title) for model in (RemovedTitle, EmbyTmdbIndex) for title in await _waiting(db, model)]
    answered = []
    for model, title in waiting[:MAX_TMDB_FETCHES_PER_SYNC]:
        details = await _ask_tmdb(tmdb_key, title.tmdb_id, title.media_type)
        if details is None:
            continue
        values = {
            "collection_id": (details.get("belongs_to_collection") or {}).get("id"),
            "enriched_at": datetime.now(UTC),
        }
        if language := details.get("original_language"):
            # A language already there is never overwritten.
            values["original_language"] = func.coalesce(model.original_language, language[:2].lower())
        await db.execute(
            update(model).where(model.id == title.id).values(values)
            .execution_options(synchronize_session=False)
        )
        answered.append(title)
    counts = {
        "enriched": len(answered),
        "left_to_enrich": len(waiting) - len(answered),
        "left_watched": sum(title.watched for _, title in waiting) - sum(title.watched for title in answered),
    }
    if waiting:
        logger.info(
            "[EMBY_INDEX] TMDB enrichment: %s done, %s left, %s of them watched",
            counts["enriched"], counts["left_to_enrich"], counts["left_watched"],
        )
    return counts

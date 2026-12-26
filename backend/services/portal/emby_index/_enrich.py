"""What TMDB adds to the index: the original language, the genres and, for a film, its collection,
how long it lasts and whether it is a Christmas one.

Asked title by title, a few at each full scan, so a fresh install does not blast hundreds of
requests at TMDB on the first crawl. The titles somebody watched come first: they are the ones
the trophies read. ``enriched_at`` says that TMDB answered, whatever it had to say, so a film
of no collection is not asked about again, and ``genre_ids`` and ``runtime_minutes`` that it did
since these are kept.
"""
import asyncio
import logging
from collections.abc import Sequence
from datetime import UTC, datetime

from sqlalchemy import Row, Select, and_, desc, func, literal, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from constants.tmdb_media import TMDB_KEYWORD_CHRISTMAS, TMDB_MEDIA_MOVIE
from core.database import release_connection
from core.http_client import get_external_client
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from models.portal.removed_title import RemovedTitle
from services.portal.played_ids import played_ids
from services.tmdb import TMDB_BASE, _tmdb_headers_sync, seconds_to_wait

logger = logging.getLogger("mediakeeper.portal.emby_index")

MAX_TMDB_FETCHES_PER_SYNC = 250
# Short: a slow TMDB must not stall the whole sync.
_TMDB_TIMEOUT_SECONDS = 5.0
# As many in a row without an answer and TMDB is down: the next scan asks again.
_SILENCES_BEFORE_STOPPING = 5

_Index = type[EmbyTmdbIndex | RemovedTitle]
type _Asked = tuple[_Index, Row]
# Titles TMDB did not answer for the last time, the one asked longest ago first.
_unanswered: dict[tuple[_Index, int], None] = {}
# How many of them, watched, are asked about again before the rest of the library. Fewer than what stops a scan.
_SECOND_TURNS = _SILENCES_BEFORE_STOPPING - 1


async def _ask_tmdb(tmdb_key: str, tmdb_id: int, media_type: str) -> dict | None:
    """What TMDB says of a title, empty for one it does not know; ``None`` when it did not answer.

    No ``language`` in the question: the neutral ``original_language`` is what is wanted.
    """
    try:
        for again in (True, False):
            res = await get_external_client().get(
                f"{TMDB_BASE}/{media_type}/{tmdb_id}",
                params={"append_to_response": "keywords"} if media_type == TMDB_MEDIA_MOVIE else None,
                headers=_tmdb_headers_sync(tmdb_key), timeout=_TMDB_TIMEOUT_SECONDS,
            )
            if res.status_code != 429 or not again:
                break
            await asyncio.sleep(seconds_to_wait(res))
        if res.status_code == 200:
            return res.json() or {}
        if res.status_code == 404:
            return {}
        logger.warning("[EMBY_INDEX] TMDB answered %s for %s/%s", res.status_code, media_type, tmdb_id)
    except Exception as e:
        logger.warning("[EMBY_INDEX] TMDB did not answer for %s/%s: %r", media_type, tmdb_id, e)
    return None


def _to_ask_about(model: _Index) -> Select:
    played = played_ids()
    return (
        select(model.id, model.tmdb_id, model.media_type, played.c.item_id.is_not(None).label("watched"))
        .outerjoin(played, played.c.item_id == model.emby_item_id)
        .where(or_(
            model.enriched_at.is_(None), model.genre_ids.is_(None),
            and_(model.media_type == TMDB_MEDIA_MOVIE, model.runtime_minutes.is_(None)),
        ))
    )


async def _waiting(db: AsyncSession, model: _Index) -> Sequence[Row]:
    # Then those whose language is missing: a trophy already reads it.
    in_order = _to_ask_about(model).order_by(desc("watched"), model.original_language.is_not(None), model.id)
    return (await db.execute(in_order)).all()


async def count_watched_to_ask(db: AsyncSession) -> int:
    """How many titles somebody watched TMDB is still to be asked about."""
    asked = [_to_ask_about(model).subquery() for model in (EmbyTmdbIndex, RemovedTitle)]
    return sum([await db.scalar(select(func.count()).where(titles.c.watched)) or 0 for titles in asked])


def _in_turn(waiting: list[_Asked]) -> list[_Asked]:
    """The watched titles first, then the library. Those TMDB said nothing of come last, or five of them would
    stop every scan: but for a few that somebody watched, and each in its turn."""
    last_asked = {title: rank for rank, title in enumerate(_unanswered)}
    again = sorted(
        (asked for asked in waiting if (asked[0], asked[1].id) in last_asked),
        key=lambda asked: last_asked[asked[0], asked[1].id],
    )
    second = [asked for asked in again if asked[1].watched][:_SECOND_TURNS]
    fresh = [asked for asked in waiting if (asked[0], asked[1].id) not in last_asked]
    return [
        *(asked for asked in fresh if asked[1].watched), *second,
        *(asked for asked in fresh if not asked[1].watched), *(asked for asked in again if asked not in second),
    ]


async def _store(db: AsyncSession, model: _Index, title: Row, details: dict) -> bool:
    """Write what TMDB said and commit. Returns whether the title was still there to write."""
    values = {
        "genre_ids": [genre["id"] for genre in details.get("genres") or [] if genre.get("id")],
        "enriched_at": datetime.now(UTC),
    }
    if details:
        # A title TMDB no longer knows keeps the one it had, as its genres below.
        values["collection_id"] = (details.get("belongs_to_collection") or {}).get("id")
    if title.media_type == TMDB_MEDIA_MOVIE:
        keywords = (details.get("keywords") or {}).get("keywords") or []
        values["christmas"] = any(keyword.get("id") == TMDB_KEYWORD_CHRISTMAS for keyword in keywords)
        values["runtime_minutes"] = details.get("runtime") or 0
    if language := details.get("original_language"):
        # Over the one already there, which can be that of the title the id had before.
        values["original_language"] = language[:2].lower()
    if not details:
        for field in {"genre_ids", "christmas"} & values.keys():
            column = getattr(model, field)
            values[field] = func.coalesce(column, literal(values[field], column.type))
    result = await db.execute(
        # Identified again meanwhile, it is another title: this answer is not about it.
        update(model).where(
            model.id == title.id, model.tmdb_id == title.tmdb_id, model.media_type == title.media_type,
        ).values(values).execution_options(synchronize_session=False)
    )
    await db.commit()
    return bool(result.rowcount)


async def enrich_index(db: AsyncSession, tmdb_key: str, *, all_watched: bool = False) -> dict[str, int]:
    """Ask TMDB about the next titles, or about ``all_watched`` ones and no other, however many they are. Counts
    those left for the next scans.

    Commits what the caller wrote, then the answers one by one: no connection waits for TMDB, and a scan that writes
    the same titles in another order never waits for one of them while this holds another.
    """
    # A watched title can leave the library before its turn comes. Once its folder is renamed the
    # plays are of its new id, and nobody reads what is remembered of the old one: that comes last.
    waiting = _in_turn([(model, title) for model in (EmbyTmdbIndex, RemovedTitle) for title in await _waiting(db, model)])
    await release_connection(db)

    enriched, silences = [], 0
    turn = [asked for asked in waiting if asked[1].watched] if all_watched else waiting[:MAX_TMDB_FETCHES_PER_SYNC]
    for model, title in turn:
        details = await _ask_tmdb(tmdb_key, title.tmdb_id, title.media_type)
        _unanswered.pop((model, title.id), None)
        if details is None:
            _unanswered[model, title.id] = None
            silences += 1
            if silences == _SILENCES_BEFORE_STOPPING:
                logger.warning("[EMBY_INDEX] TMDB enrichment stopped: %s titles in a row without an answer", silences)
                break
            continue
        silences = 0
        if await _store(db, model, title, details):
            enriched.append(title)

    counts = {
        "enriched": len(enriched),
        "left_to_enrich": len(waiting) - len(enriched),
        "left_watched": sum(title.watched for _, title in waiting) - sum(title.watched for title in enriched),
    }
    if waiting:
        logger.info(
            "[EMBY_INDEX] TMDB enrichment: %s done, %s left, %s of them watched",
            counts["enriched"], counts["left_to_enrich"], counts["left_watched"],
        )
    return counts

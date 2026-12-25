"""What TMDB lists of the series somebody watched and no library holds any more.

One removed as soon as it was finished never waited for a trophy to count it: the list of its episodes says
if it was. Only a series that has ended is listed, the others have more to come.
"""
import logging
from collections import Counter, defaultdict
from collections.abc import Collection, Set
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, or_, select, union_all
from sqlalchemy.ext.asyncio import AsyncSession

from constants.tmdb_status import TMDB_TERMINAL_STATUSES
from core.database import insert_into, release_connection
from models.library_title import LibraryTitle
from models.playback_stats import PlaybackSession
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from models.portal.removed_title import RemovedTitle
from models.portal.series_outline import SeriesOutline
from services.portal.played_ids import played_ids
from services.portal.trophy_rules import are_known, load_libraries
from services.watchlist_scanner import TmdbSilent, ask_tmdb

logger = logging.getLogger("mediakeeper.portal.emby_index")

# One with nothing to say, or not of every season, may have ended since, or have come back and been watched to its end.
_ASK_AGAIN_AFTER = timedelta(days=30)
# Readings that missed a series, a day of them: asked about before its titles leave the library for good, which
# says until then how it numbered them.
_GONE_AFTER = 24

type _Seasons = dict[int, list[int] | None]


class _OutOfCallsError(Exception):
    pass


class _Tmdb:
    """TMDB, for as many questions as this scan has left."""

    def __init__(self, db: AsyncSession, calls: int) -> None:
        self._db, self._calls = db, calls

    async def ask(self, path: str) -> dict:
        """Empty for what it does not know. Raises ``TmdbSilent`` when it does not answer."""
        if self._calls <= 0:
            raise _OutOfCallsError
        self._calls -= 1
        return await ask_tmdb(self._db, path, strict=True) or {}


async def outline_gone_series(db: AsyncSession, calls: int) -> int:
    """Ask TMDB about the next of them, in ``calls`` at most. Returns how many are left for the next scans.

    Each answer is committed as it comes: the next scan goes on with one cut short."""
    libraries = await load_libraries(db)
    if not libraries or not are_known(libraries):
        return 0  # Every series would pass for gone.
    now, tmdb = datetime.now(UTC), _Tmdb(db, calls)
    waiting = await _waiting(db, now)
    left = len(waiting)
    try:
        for tmdb_id, item_ids in waiting.items():
            played, last_held = await _episodes_played(db, item_ids), await _episodes_last_held(db, tmdb_id)
            await release_connection(db)
            await _store(db, tmdb_id, await _seasons_of(tmdb, tmdb_id, played, last_held), now)
            left -= 1
    except TmdbSilent:
        logger.warning("[EMBY_INDEX] TMDB did not answer about a series no library holds any more")
    except _OutOfCallsError:
        logger.debug("[EMBY_INDEX] no question left for TMDB in this scan")
    if waiting:
        logger.info("[EMBY_INDEX] Series no library holds any more: %s asked about, %s left", len(waiting) - left, left)
    return left


async def _waiting(db: AsyncSession, now: datetime) -> dict[int, set[str]]:
    """Those to ask about, with every id the media server gave them. In no order: one TMDB never answers about
    would otherwise stop each scan at the same place."""
    numbered = union_all(*(
        select(model.tmdb_id, model.emby_item_id).where(model.media_type == "tv") for model in (EmbyTmdbIndex, RemovedTitle)
    )).subquery()
    played = played_ids()
    held = select(LibraryTitle.tmdb_id).where(
        LibraryTitle.item_type == "Episode", LibraryTitle.tmdb_id.is_not(None), LibraryTitle.missed_readings < _GONE_AFTER,
    )
    waiting = defaultdict(set)
    for tmdb_id, item_id, seasons in await db.execute(
        select(numbered.c.tmdb_id, numbered.c.emby_item_id, SeriesOutline.seasons)
        .join(played, played.c.item_id == numbered.c.emby_item_id)
        .outerjoin(SeriesOutline, SeriesOutline.tmdb_id == numbered.c.tmdb_id)
        .where(
            numbered.c.tmdb_id.not_in(held),
            or_(SeriesOutline.tmdb_id.is_(None), SeriesOutline.asked_at < now - _ASK_AGAIN_AFTER),
        )
        .order_by(func.random())
    ):
        if not seasons or None in seasons.values():
            waiting[tmdb_id].add(item_id)
    return waiting


async def _episodes_played(db: AsyncSession, item_ids: Collection[str]) -> set[tuple[int, int]]:
    """Their season and their number, by anybody and to the end or not: nobody has finished more."""
    played = await db.execute(
        select(PlaybackSession.season_number, PlaybackSession.episode_number).where(
            # Some imported plays only bear the id of their series.
            or_(PlaybackSession.series_id.in_(item_ids), PlaybackSession.item_id.in_(item_ids)),
            PlaybackSession.season_number > 0, PlaybackSession.episode_number.is_not(None),
        ).distinct()
    )
    return {(season, episode) for season, episode in played}


async def _episodes_last_held(db: AsyncSession, tmdb_id: int) -> set[tuple[int, int]]:
    held = await db.execute(select(
        LibraryTitle.season_number, LibraryTitle.episode_number, func.coalesce(LibraryTitle.last_episode_number, LibraryTitle.episode_number),
    ).where(
        LibraryTitle.item_type == "Episode", LibraryTitle.tmdb_id == tmdb_id,
        LibraryTitle.season_number > 0, LibraryTitle.episode_number.is_not(None),
    ))
    return {(season, episode) for season, first, last in held for episode in range(first, last + 1)}


async def _seasons_of(
    tmdb: _Tmdb, tmdb_id: int, played: Set[tuple[int, int]], held: Set[tuple[int, int]],
) -> _Seasons | None:
    """``None`` when nobody can be told to have finished any of it. One episode beyond the list, held by a library or
    played by anybody, says that the library numbered them otherwise, or took it for another series."""
    series = await tmdb.ask(f"/tv/{tmdb_id}")
    if (series.get("status") or "").lower() not in TMDB_TERMINAL_STATUSES:
        return None
    counts = {
        season["season_number"]: season["episode_count"] for season in series.get("seasons") or ()
        if season.get("season_number") and season.get("episode_count")  # The specials aside.
    }
    seasons: _Seasons = dict.fromkeys(counts)
    seen = Counter(season for season, _ in played)
    for number, count in counts.items():
        if count <= seen[number]:
            season = await tmdb.ask(f"/tv/{tmdb_id}/season/{number}")
            episodes = [episode.get("episode_number") for episode in season.get("episodes") or ()]
            if len(episodes) == count and None not in episodes:
                seasons[number] = episodes
    if any(season not in counts or episode not in (seasons[season] or [episode]) for season, episode in played | held):
        return None
    return seasons if any(seasons.values()) else None


async def _store(db: AsyncSession, tmdb_id: int, seasons: _Seasons | None, now: datetime) -> None:
    upsert = insert_into(db, SeriesOutline)
    await db.execute(upsert.values(tmdb_id=tmdb_id, seasons=seasons, asked_at=now).on_conflict_do_update(
        index_elements=["tmdb_id"], set_={"seasons": upsert.excluded.seasons, "asked_at": upsert.excluded.asked_at},
    ))
    await db.commit()

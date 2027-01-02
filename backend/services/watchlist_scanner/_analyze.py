"""Analyze an Emby series: build the full detail (seasons/episodes)."""
import asyncio
import logging
from datetime import date

from sqlalchemy.ext.asyncio import AsyncSession

from ._emby import EmbyUnavailable, _get_emby_episodes
from ._stamp import stamp_episodes
from ._tmdb import TmdbSilent, Turns, _tmdb_season, _tmdb_series

logger = logging.getLogger("mediakeeper.watchlist.scanner")

_SCAN_CONCURRENCY = 4
# The series TMDB said nothing of the last time, by the id the media server gives them.
_unanswered: dict = {}


async def _analyze_one(db: AsyncSession, emby_item: dict) -> dict | None:
    """Analyze an Emby series -> return the full detail with every episode per season, ``None`` when
    it lacks none. Raises ``TmdbSilent`` when nothing can be said of it."""
    tmdb_id_str = emby_item.get("ProviderIds", {}).get("Tmdb")
    if not tmdb_id_str:
        return None
    tmdb_id = int(tmdb_id_str)
    series_id = emby_item.get("Id", "")

    td = await _tmdb_series(db, tmdb_id, strict=True)
    if not td:
        return None

    emby_episodes = await _get_emby_episodes(db, series_id, present_only=True, strict=True)
    pp = td.get("poster_path", "")

    seasons_detail = []
    for si in td.get("seasons", []):
        sn = si.get("season_number", 0)
        if sn == 0:
            continue
        sd = await _tmdb_season(db, tmdb_id, sn, strict=True)
        if not sd:
            continue

        eps = [
            {"episode": ep.get("episode_number"), "name": ep.get("name", ""), "air_date": ep.get("air_date", "")}
            for ep in sd.get("episodes", [])
        ]
        seasons_detail.append({
            "season": sn,
            "name": si.get("name", f"Saison {sn}"),
            "episode_count_tmdb": len(eps),
            "episodes": eps,
        })

    series = {
        "series_id": series_id, "tmdb_id": tmdb_id,
        "library_id": emby_item.get("ParentId", ""),
        # Series name from TMDB (localizable per viewer at read-time); Emby name fallback.
        "name": td.get("name") or emby_item.get("Name", ""),
        "year": (emby_item.get("PremiereDate") or "")[:4],
        "poster": f"https://image.tmdb.org/t/p/w300{pp}" if pp else "",
        "emby_poster": f"/api/emby/image/{series_id}",
        "overview": (td.get("overview") or "")[:400],
        "status": td.get("status", ""),
        "total_seasons": td.get("number_of_seasons", 0),
        "total_episodes": td.get("number_of_episodes", 0),
        "first_air_date": td.get("first_air_date", ""),
        "seasons": seasons_detail,
    }
    missing, upcoming = stamp_episodes(series, emby_episodes, date.today().isoformat())
    return series | {"missing_count": missing, "upcoming_count": upcoming} if missing or upcoming else None


async def _attempt(db: AsyncSession, item: dict) -> tuple[dict | None, int | None, bool]:
    """What one series lacks, then its TMDB id when it could be told, be it that it lacks nothing, then
    whether TMDB was silent."""
    try:
        analyzed = await _analyze_one(db, item)
        return analyzed, int(item.get("ProviderIds", {}).get("Tmdb") or 0) or None, False
    except TmdbSilent:
        return None, None, True
    except EmbyUnavailable:
        # Emby is down: aborting beats finishing with a shrunken list
        # that would then be stored in place of the real one.
        raise
    except Exception as e:
        logger.error("Error analyse %s: %s", item.get("Name", "?"), e)
        return None, None, False


async def _analyze_series_batch(
    db: AsyncSession,
    series_list: list[dict],
    progress_cb=None,
) -> tuple[list[dict], set[int], bool]:
    """Analyze several series with bounded concurrency. Returns those that lack an episode, then
    the TMDB ids of all it could tell about, then whether it stopped there, TMDB being down."""
    if not series_list:
        return [], set(), False
    turns, has_stopped, is_cut = Turns(_unanswered), False, False
    series_list = turns.in_order(series_list, lambda item: item.get("Id"))

    semaphore = asyncio.Semaphore(_SCAN_CONCURRENCY)
    total = len(series_list)
    completed = 0
    results: list[dict] = []
    told: set[int] = set()

    async def _run_one(item: dict):
        async with semaphore:
            # Stopped, those under way end by themselves: cut while it reads the database, one of
            # them would close the connection of the scan, and nothing could be stored.
            return None if has_stopped else (item, *await _attempt(db, item))

    tasks = [asyncio.create_task(_run_one(item)) for item in series_list]
    try:
        for task in asyncio.as_completed(tasks):
            if (answer := await task) is None:
                continue
            item, analyzed, tmdb_id, was_silent = answer
            completed += 1
            if progress_cb:
                progress_cb(completed, total, item.get("Name", ""))
            if analyzed:
                results.append(analyzed)
            if tmdb_id:
                told.add(tmdb_id)
                turns.heard(item.get("Id"))
            if was_silent and turns.silent(item.get("Id")) and not has_stopped:
                has_stopped, is_cut = True, turns.is_down
                logger.warning("[WATCHLIST] stopped after %s series of %s: TMDB does not answer", completed, total)
    finally:
        for task in tasks:
            if not task.done():
                task.cancel()

    return results, told, is_cut

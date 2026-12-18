"""Full and incremental scans + background scan."""
import json
import logging
import time
from datetime import date

from sqlalchemy.ext.asyncio import AsyncSession

from constants.background_jobs import SCAN_FAILED
from constants.watchlist import SCAN_RESULTS_KEY
from services.settings import set_watchlist_data

from . import _state
from ._analyze import _analyze_one, _analyze_series_batch
from ._emby import EmbyUnavailable, _get_all_emby_series, _get_emby_episodes

logger = logging.getLogger("mediakeeper.watchlist.scanner")


def dedupe_by_tmdb(series: list[dict]) -> list[dict]:
    """Collapse entries sharing the same `tmdb_id`, keeping the best Emby copy.

    Emby may expose the same TV series several times (split versions, multiple
    libraries) — each item produces a distinct analysis with an identical
    `tmdb_id`. The frontend keys its list by `tmdb_id`, so we keep the copy
    with the lowest `missing_count` (most episodes locally available).
    """
    best: dict[int, dict] = {}
    out: list[dict] = []
    for entry in series:
        tid = entry.get("tmdb_id")
        if tid is None:
            out.append(entry)
            continue
        current = best.get(tid)
        if current is None:
            best[tid] = entry
        elif entry.get("missing_count", 0) < current.get("missing_count", 0):
            best[tid] = entry
    out.extend(best.values())
    return out


async def full_scan(db: AsyncSession, library_id: str = "", progress_cb=None) -> dict:
    """Full scan — stores the results in the DB."""
    if not await _state.try_start_scan("full"):
        return {"error": "scan_already_running", "status": _state.get_scan_status()}

    logger.info("[WATCHLIST] Full scan started...")
    try:
        series_list = await _get_all_emby_series(db, library_id, strict=True)
        results = await _analyze_series_batch(db, series_list, progress_cb=progress_cb)
        results = dedupe_by_tmdb(results)
        total_m = sum(a["missing_count"] for a in results)
        total_u = sum(a["upcoming_count"] for a in results)

        results.sort(key=lambda x: x["missing_count"], reverse=True)
        data = {"series": results, "total_missing": total_m, "total_upcoming": total_u,
                "scan_time": time.time()}

        await set_watchlist_data(db, SCAN_RESULTS_KEY, json.dumps(data))
        _state.set_cache(data)
        logger.info("[WATCHLIST] Scan complete : %s series, %s missing, %s upcoming", len(results), total_m, total_u)
        _state.finish_scan()
        return data
    except EmbyUnavailable as exc:
        # Nothing was written: the previous results stay served as they were.
        _state.finish_scan(error=exc.code)
        raise
    except Exception:
        # The status shows a code; the caller logs the exception itself.
        _state.finish_scan(error=SCAN_FAILED)
        raise


def _by_tmdb_id(emby_series: list[dict]) -> dict[int, dict]:
    """Index Emby items by their TMDB id, skipping the ones without one."""
    indexed: dict[int, dict] = {}
    for item in emby_series:
        tid = item.get("ProviderIds", {}).get("Tmdb")
        if tid:
            indexed[int(tid)] = item
    return indexed


def _restamp_cached_seasons(
    cached: dict, emby_episodes: dict[tuple[int, int], list[str]], today: str,
) -> tuple[int, int]:
    """Re-stamp a cached series' episodes against what Emby holds right now.

    Mutates ``cached`` in place (episode status, audio languages, per-season
    totals) and returns its ``(missing, upcoming)`` counts.
    """
    m_count, u_count = 0, 0
    for season in cached.get("seasons", []):
        all_present = True
        for ep in season.get("episodes", []):
            sn, en = season["season"], ep["episode"]
            present = (sn, en) in emby_episodes
            air = ep.get("air_date", "")

            if present:
                ep["status"] = "present"
                langs = emby_episodes.get((sn, en)) or []
                if langs:
                    ep["audio_languages"] = langs
                else:
                    ep.pop("audio_languages", None)
            else:
                ep.pop("audio_languages", None)
                all_present = False
                if air and air > today:
                    ep["status"] = "upcoming"
                    u_count += 1
                else:
                    ep["status"] = "missing"
                    m_count += 1

        season["all_present"] = all_present
        season["episode_count_emby"] = sum(1 for e in season["episodes"] if e["status"] == "present")
    return m_count, u_count


async def _analyze_newcomers(
    db: AsyncSession, emby_by_tmdb: dict[int, dict], new_ids: set[int],
) -> list[dict]:
    """Analyse the series Emby has gained since the last scan.

    One series TMDB cannot answer for is skipped; an unreachable Emby is not,
    since the caller must then leave the stored results alone.
    """
    analyzed: list[dict] = []
    for tid in new_ids:
        try:
            one = await _analyze_one(db, emby_by_tmdb[tid])
        except EmbyUnavailable:
            raise
        except Exception as e:
            logger.error("Error analyzing new series TMDB#%s: %s", tid, e)
            continue
        if one:
            analyzed.append(one)
    return analyzed


async def incremental_scan(db: AsyncSession) -> dict:
    """
    Incremental scan: compare the current Emby list with the cache.
    - New series -> full analysis
    - Removed series -> removed from cache
    - Existing series -> only update episode statuses
    """
    if not await _state.try_start_scan("incremental"):
        return {"error": "scan_already_running", "status": _state.get_scan_status()}

    try:
        old = await _state._load_from_db(db)
        if not old or not old.get("series"):
            _state.finish_scan()
            return await full_scan(db)

        logger.info("[WATCHLIST] Incremental scan...")

        emby_by_tmdb = _by_tmdb_id(await _get_all_emby_series(db, strict=True))
        old_by_tmdb = {s["tmdb_id"]: s for s in old["series"]}

        new_ids = set(emby_by_tmdb.keys()) - set(old_by_tmdb.keys())
        removed_ids = set(old_by_tmdb.keys()) - set(emby_by_tmdb.keys())

        updated_series = []
        today = date.today().isoformat()

        for tid, cached in old_by_tmdb.items():
            if tid in removed_ids:
                continue

            emby_item = emby_by_tmdb.get(tid)
            if not emby_item:
                updated_series.append(cached)
                continue

            series_id = emby_item.get("Id", "")
            emby_episodes = await _get_emby_episodes(db, series_id, strict=True)
            m_count, u_count = _restamp_cached_seasons(cached, emby_episodes, today)

            cached["missing_count"] = m_count
            cached["upcoming_count"] = u_count
            cached["series_id"] = series_id
            cached["emby_poster"] = f"/api/emby/image/{series_id}"
            cached["library_id"] = emby_item.get("ParentId", cached.get("library_id", ""))

            if m_count > 0 or u_count > 0:
                updated_series.append(cached)

        updated_series += await _analyze_newcomers(db, emby_by_tmdb, new_ids)

        updated_series = dedupe_by_tmdb(updated_series)
        updated_series.sort(key=lambda x: x["missing_count"], reverse=True)
        total_m = sum(s["missing_count"] for s in updated_series)
        total_u = sum(s["upcoming_count"] for s in updated_series)

        data = {"series": updated_series, "total_missing": total_m, "total_upcoming": total_u,
                "scan_time": time.time()}

        await set_watchlist_data(db, SCAN_RESULTS_KEY, json.dumps(data))
        _state.set_cache(data)

        logger.info("[WATCHLIST] Incremental: +%s new, -%s removed, %s missing", len(new_ids), len(removed_ids), total_m)
        _state.finish_scan()
        return data
    except EmbyUnavailable as exc:
        # Nothing was written: the previous results stay served as they were.
        _state.finish_scan(error=exc.code)
        raise
    except Exception:
        _state.finish_scan(error=SCAN_FAILED)
        raise


async def run_background_scan():
    if not _state.engine_ref[0]:
        return
    try:
        async with AsyncSession(_state.engine_ref[0]) as db:
            existing = await _state._load_from_db(db)
            if existing and existing.get("series"):
                await incremental_scan(db)
            else:
                await full_scan(db)
    except EmbyUnavailable as exc:
        # Routine on a restarting media server: the stored results are intact,
        # the next pass will catch up. No stack trace for an expected outage.
        logger.warning("[WATCHLIST] Scan skipped (%s), stored results kept", exc.code)
    except Exception:
        logger.exception("[WATCHLIST] Error scan background")

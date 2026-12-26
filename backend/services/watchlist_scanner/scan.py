"""Full and incremental scans + background scan."""
import json
import logging
import time
from collections.abc import Collection
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.background_jobs import SCAN_FAILED
from constants.watchlist import SCAN_RESULTS_KEY
from models.library_title import LibraryTitle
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


async def _untold(
    db: AsyncSession, before: dict, told: Collection[int], listed: Collection[int],
) -> tuple[list[dict], list[dict], set[int]]:
    """What the last scan said of the series this one could not tell about, for as long as the
    libraries hold them: those to show, then those the media server lists no more, that only the
    trophies still read. Listing none at all, it has not read its libraries yet. Last, the TMDB ids
    of those TMDB told about one day."""
    held = set(await db.scalars(
        select(LibraryTitle.tmdb_id).where(LibraryTitle.item_type == "Episode", LibraryTitle.tmdb_id.isnot(None)).distinct()
    ))
    kept = [one for one in (*before.get("series", ()), *before.get("away", ())) if one.get("tmdb_id") in held.difference(told)]
    return (
        [one for one in kept if not listed or one["tmdb_id"] in listed],
        [one for one in kept if listed and one["tmdb_id"] not in listed],
        held.intersection(before.get("told", ())),
    )


async def _store(db: AsyncSession, series: list[dict], away: list[dict], told_at: float, told: set[int]) -> dict:
    """``told_at``: when TMDB last told of what is missing or to come, ``told``: of which series, that day or
    before. ``scan_time`` is when the media server was last asked, for the page."""
    series = sorted(dedupe_by_tmdb(series), key=lambda x: x["missing_count"], reverse=True)
    data = {
        "series": series, "away": away,
        "total_missing": sum(one["missing_count"] for one in series),
        "total_upcoming": sum(one["upcoming_count"] for one in series),
        "scan_time": time.time(), "told_at": told_at, "told": sorted(told),
    }
    await set_watchlist_data(db, SCAN_RESULTS_KEY, json.dumps(data))
    _state.set_cache(data)
    return data


async def full_scan(db: AsyncSession, library_id: str = "", progress_cb=None) -> dict:
    """Full scan — stores the results in the DB."""
    if not await _state.try_start_scan("full"):
        return {"error": "scan_already_running", "status": _state.get_scan_status()}

    logger.info("[WATCHLIST] Full scan started...")
    try:
        series_list = await _get_all_emby_series(db, library_id, strict=True)
        # Four are asked about at once on this session: while the first opens its connection, all the others would fail.
        await db.connection()
        results, told = await _analyze_series_batch(db, series_list, progress_cb=progress_cb)
        listed = _by_tmdb_id(series_list)
        before = await _state._load_from_db(db) or {}
        kept, away, known = await _untold(db, before, told, listed)
        kept = [one for one in kept if one["tmdb_id"] not in listed or await _restamped(db, one, listed[one["tmdb_id"]])]
        data = await _store(db, results + kept, away, time.time() if told else before.get("told_at", 0), told | known)
        if silent := len(listed.keys() - told):
            logger.warning("[WATCHLIST] TMDB did not tell about %s series, left as they were", silent)
        logger.info(
            "[WATCHLIST] Scan complete : %s series, %s missing, %s upcoming",
            len(data["series"]), data["total_missing"], data["total_upcoming"],
        )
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
        tid = str(item.get("ProviderIds", {}).get("Tmdb") or "")
        if tid.isdecimal():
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


async def _restamped(db: AsyncSession, cached: dict, emby_item: dict) -> bool:
    """Bring a series of a former scan up to what Emby holds of it now. Whether it still lacks an episode."""
    series_id = emby_item.get("Id", "")
    emby_episodes = await _get_emby_episodes(db, series_id, present_only=True, strict=True)
    missing, upcoming = _restamp_cached_seasons(cached, emby_episodes, date.today().isoformat())
    cached.update(
        missing_count=missing, upcoming_count=upcoming, series_id=series_id,
        emby_poster=f"/api/emby/image/{series_id}", library_id=emby_item.get("ParentId", cached.get("library_id", "")),
    )
    return bool(missing or upcoming)


async def incremental_scan(db: AsyncSession) -> dict:
    """
    Incremental scan: compare the current Emby list with the cache.
    - New series -> full analysis
    - Removed series -> no longer shown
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
        told_at = old.get("told_at", 0)

        emby_by_tmdb = _by_tmdb_id(await _get_all_emby_series(db, strict=True))
        old_by_tmdb = {s["tmdb_id"]: s for s in (*old.get("away", ()), *old["series"])}

        new_ids = set(emby_by_tmdb.keys()) - set(old_by_tmdb.keys())

        updated_series = [
            cached for tid, cached in old_by_tmdb.items()
            if tid in emby_by_tmdb and await _restamped(db, cached, emby_by_tmdb[tid])
        ]
        updated_series += await _analyze_newcomers(db, emby_by_tmdb, new_ids)

        kept, away, known = await _untold(db, old, emby_by_tmdb, emby_by_tmdb)
        latest = await _state._load_from_db(db) or {}
        if latest.get("told_at", 0) > told_at:
            # The worker finished its own meanwhile: it asked TMDB about them all, this one did not.
            _state.finish_scan()
            return latest
        data = await _store(db, updated_series + kept, away, told_at, known)
        logger.info(
            "[WATCHLIST] Incremental: +%s new, %s no longer listed, %s missing",
            len(new_ids), len(old_by_tmdb.keys() - emby_by_tmdb.keys()), data["total_missing"],
        )
        _state.finish_scan()
        return data
    except EmbyUnavailable as exc:
        # Nothing was written: the previous results stay served as they were.
        _state.finish_scan(error=exc.code)
        raise
    except Exception:
        _state.finish_scan(error=SCAN_FAILED)
        raise


async def run_background_scan(*, full: bool = False):
    if not _state.engine_ref[0]:
        return
    try:
        async with AsyncSession(_state.engine_ref[0]) as db:
            existing = None if full else await _state._load_from_db(db)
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

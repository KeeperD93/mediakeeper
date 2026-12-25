"""
Watchlist API routes v3 — persistent scan, results from DB.
"""

from contextlib import contextmanager
from datetime import date, timedelta
import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import get_db
from core.i18n import get_request_locale
from api.auth import get_current_user, require_csrf
from models.user import User
from models.watchlist_scans import WatchlistScan
from services.tmdb import get_media_detail, release_before_tmdb, tmdb_language
from services.watchlist import (
    get_series_libraries, get_scan_results, get_scan_status,
    full_scan, incremental_scan,
    get_calendar, refresh_calendar_month, invalidate_calendar_cache,
    get_ignored, add_ignored, remove_ignored,
    get_tracked, add_tracked, remove_tracked,
    search_tmdb_multi,
)
from services.watchlist_scanner import EmbyUnavailable, ensure_cache_loaded
from services.watchlist_scanner._localize import (
    localize_series_list, localize_calendar_items, localize_tracked_items,
)
from services.watchlist_scanner._state import get_cache
from services.watchlist_scanner._tmdb import _tmdb_series, _tmdb_season

logger = logging.getLogger("mediakeeper.api.watchlist")
router = APIRouter(prefix="/api/watchlist", tags=["watchlist"])


@contextmanager
def _emby_answers():
    """Name the outage to the screen instead of letting it read a failure as emptiness.

    Every route that asks Emby in strict mode wraps its call: the client gets the code
    and words it, where an empty list would have looked like a real answer.
    """
    try:
        yield
    except EmbyUnavailable as exc:
        raise HTTPException(status_code=503, detail=exc.code) from exc


# Allowed TMDB media types for tracked items — single source for the
# Pydantic pattern and the runtime check below.
_MEDIA_TYPES = ("movie", "tv")
_MEDIA_TYPE_PATTERN = f"^({'|'.join(_MEDIA_TYPES)})$"

async def _invalidate_calendar_cache(db: AsyncSession):
    """Invalidate the in-memory calendar cache AND the DB cache."""
    invalidate_calendar_cache()
    # Delete calendar.* entries in DB to force regeneration; flush first so
    # the SELECT sees any pending writes from the caller's session.
    await db.flush()
    result = await db.execute(
        select(WatchlistScan.id).where(WatchlistScan.scan_key.like("calendar.%"))
    )
    ids = [row[0] for row in result.fetchall()]
    if ids:
        await db.execute(delete(WatchlistScan).where(WatchlistScan.id.in_(ids)))
        logger.info("[watchlist] Invalidated %s calendar cache entries", len(ids))
    else:
        logger.info("[watchlist] No calendar cache entries to invalidate")
    await db.commit()
    # Force SQLAlchemy to re-read from the DB on subsequent queries
    db.expire_all()


def _shown(scan: dict) -> dict:
    """Without what only the trophies read: the series the media server lists no more, those TMDB told about."""
    return {key: value for key, value in scan.items() if key not in ("away", "told")}


@router.get("/libraries")
async def list_libraries(db: AsyncSession = Depends(get_db), _: User = Depends(get_current_user)):
    with _emby_answers():
        return await get_series_libraries(db, strict=True)


@router.get("/scan")
async def scan(
    locale: str = Depends(get_request_locale),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Latest scan results (from DB/cache), display fields localized to the
    viewer. Does not relaunch a scan."""
    results = await get_scan_results(db)
    return {**_shown(results), "series": await localize_series_list(db, results.get("series", []), locale)}


@router.post("/scan/refresh")
async def scan_refresh(
    db: AsyncSession = Depends(get_db),
    csrf_protected: None = Depends(require_csrf),
    _: User = Depends(get_current_user),
):
    """Start an incremental scan (or a full one if no result exists)."""
    with _emby_answers():
        result = await incremental_scan(db)
    if result.get("error") == "scan_already_running":
        raise HTTPException(status_code=409, detail="scan_already_running")
    return _shown(result)


@router.post("/scan/full")
async def scan_full(
    db: AsyncSession = Depends(get_db),
    csrf_protected: None = Depends(require_csrf),
    _: User = Depends(get_current_user),
):
    """Force a full scan."""
    with _emby_answers():
        result = await full_scan(db)
    if result.get("error") == "scan_already_running":
        raise HTTPException(status_code=409, detail="scan_already_running")
    return _shown(result)


@router.get("/scan/status")
async def scan_status(db: AsyncSession = Depends(get_db), _: User = Depends(get_current_user)):
    """Cache summary (for the dashboard tile and the badge of the menu)."""
    await ensure_cache_loaded(db)
    return get_scan_status()


@router.get("/calendar")
async def calendar(
    year: int = Query(...), month: int = Query(..., ge=1, le=12),
    locale: str = Depends(get_request_locale),
    db: AsyncSession = Depends(get_db), _: User = Depends(get_current_user),
):
    with _emby_answers():
        items = await get_calendar(db, year, month)
    return await localize_calendar_items(db, items, locale)


@router.post("/calendar/refresh")
async def calendar_refresh(
    year: int = Query(...), month: int = Query(..., ge=1, le=12),
    db: AsyncSession = Depends(get_db),
    csrf_protected: None = Depends(require_csrf),
    _: User = Depends(get_current_user),
):
    """Force regeneration of a calendar month."""
    with _emby_answers():
        return await refresh_calendar_month(db, year, month)


# Ignored

class IgnoreRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    keys: list[Annotated[str, Field(max_length=512)]] = Field(max_length=1000)

@router.get("/ignored")
async def list_ignored(db: AsyncSession = Depends(get_db), _: User = Depends(get_current_user)):
    return {"ignored": await get_ignored(db)}

@router.post("/ignored/add")
async def ignore_add(
    req: IgnoreRequest,
    db: AsyncSession = Depends(get_db),
    csrf_protected: None = Depends(require_csrf),
    _: User = Depends(get_current_user),
):
    await add_ignored(db, req.keys)
    return {"success": True}

@router.post("/ignored/remove")
async def ignore_remove(
    req: IgnoreRequest,
    db: AsyncSession = Depends(get_db),
    csrf_protected: None = Depends(require_csrf),
    _: User = Depends(get_current_user),
):
    await remove_ignored(db, req.keys)
    return {"success": True}


# Tracking

class TrackRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tmdb_id: int
    media_type: str = Field(pattern=_MEDIA_TYPE_PATTERN)
    name: str = Field(default="", max_length=500)
    poster: str = Field(default="", max_length=1000)
    overview: str = Field(default="", max_length=5000)
    release_date: str = Field(default="", max_length=32)
    year: str = Field(default="", max_length=32)
    total_seasons: int = Field(default=0, ge=0)
    total_episodes: int = Field(default=0, ge=0)

class UntrackRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tmdb_id: int
    media_type: str = Field(pattern=_MEDIA_TYPE_PATTERN)

@router.get("/tracked")
async def list_tracked(
    locale: str = Depends(get_request_locale),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    return await localize_tracked_items(db, await get_tracked(db), locale)

@router.post("/tracked/add")
async def track_add(
    req: TrackRequest,
    db: AsyncSession = Depends(get_db),
    csrf_protected: None = Depends(require_csrf),
    _: User = Depends(get_current_user),
):
    r = await add_tracked(db, req.model_dump())
    await _invalidate_calendar_cache(db)
    return {"success": True, "count": len(r)}

@router.post("/tracked/remove")
async def track_remove(
    req: UntrackRequest,
    db: AsyncSession = Depends(get_db),
    csrf_protected: None = Depends(require_csrf),
    _: User = Depends(get_current_user),
):
    r = await remove_tracked(db, req.tmdb_id, req.media_type)
    await _invalidate_calendar_cache(db)
    return {"success": True, "count": len(r)}


# Search

@router.get("/search")
async def search(
    q: str = Query(..., min_length=2), locale: str = Depends(get_request_locale),
    db: AsyncSession = Depends(get_db), _: User = Depends(get_current_user),
):
    return await search_tmdb_multi(db, q, tmdb_language(locale))


# TMDB detail

@router.get("/tmdb/{media_type}/{tmdb_id}")
async def tmdb_detail(media_type: str, tmdb_id: int, locale: str = Depends(get_request_locale), db: AsyncSession = Depends(get_db), _: User = Depends(get_current_user)):
    """Full details of a movie or series from TMDB."""
    if media_type not in _MEDIA_TYPES:
        return {"error": "invalid_media_type"}
    await release_before_tmdb(db)
    return await get_media_detail(media_type, tmdb_id, db, locale=locale)


# Upcoming episodes

@router.get("/upcoming")
async def upcoming_episodes(
    locale: str = Depends(get_request_locale),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Upcoming episodes (sorted by air_date), display fields localized to the
    viewer's locale (``X-MK-Locale`` header).

    The scan cache holds language-neutral structure (which episodes are
    upcoming) plus French display fields. The series name / poster /
    episode title are re-resolved here in the viewer's language via the
    per-(id, lang) TMDB cache, so a viewer in English sees English.
    """
    await ensure_cache_loaded(db)
    scan_cache = get_cache()
    if not get_scan_status().get("ready") or not scan_cache:
        return []

    cutoff = (date.today() - timedelta(days=2)).isoformat()
    tmdb_lang = tmdb_language(locale)

    # 1) Collect the language-neutral upcoming structure from the scan cache.
    pending = []
    for series in scan_cache.get("series", []):
        for season in series.get("seasons", []):
            for ep in season.get("episodes", []):
                if ep.get("status") == "upcoming" and ep.get("air_date") and ep["air_date"] >= cutoff:
                    pending.append({
                        "tmdb_id": series.get("tmdb_id"),
                        "emby_poster": series.get("emby_poster", ""),
                        "season": season.get("season", 0),
                        "episode": ep.get("episode", 0),
                        "air_date": ep.get("air_date", ""),
                    })
    pending.sort(key=lambda x: x["air_date"])
    pending = pending[:30]

    # 2) Resolve name / poster / episode title in the viewer's language.
    #    Memoized per request; the per-(id, lang) TMDB cache means the
    #    default locale hits the scanner's cache and others fetch once / 6h.
    await release_before_tmdb(db)
    series_memo: dict[int, tuple[str, str]] = {}
    season_memo: dict[tuple[int, int], dict[int, str]] = {}
    out = []
    for it in pending:
        tid = it["tmdb_id"]
        if tid and tid not in series_memo:
            sd = await _tmdb_series(db, tid, tmdb_lang)
            pp = sd.get("poster_path", "") if sd else ""
            poster = f"https://image.tmdb.org/t/p/w300{pp}" if pp else it["emby_poster"]
            series_memo[tid] = (sd.get("name", "") if sd else "", poster)
        series_name, poster = series_memo.get(tid, ("", it["emby_poster"]))

        skey = (tid, it["season"])
        if tid and skey not in season_memo:
            sd2 = await _tmdb_season(db, tid, it["season"], tmdb_lang)
            season_memo[skey] = {
                e.get("episode_number"): e.get("name", "")
                for e in (sd2.get("episodes", []) if sd2 else [])
            }
        episode_name = season_memo.get(skey, {}).get(it["episode"], "")

        out.append({
            "series_name": series_name,
            "poster": poster,
            "tmdb_id": tid,
            "season": it["season"],
            "episode": it["episode"],
            "episode_name": episode_name,
            "air_date": it["air_date"],
        })
    return out

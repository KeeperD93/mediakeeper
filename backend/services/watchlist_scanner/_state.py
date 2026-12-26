"""Shared mutable state of the watchlist scanner (scan cache + calendar + engine ref)."""
import asyncio
import json
import logging
from collections.abc import Coroutine
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.watchlist import SCAN_RESULTS_KEY
from core.async_utils import safe_create_task
from models.watchlist_scans import WatchlistScan

logger = logging.getLogger("mediakeeper.watchlist.scanner")

# engine reference injected from main.py
engine_ref: list = [None]

# In-memory cache (DB mirror, loaded at startup)
_cache: dict | None = None   # {"series": [...], "total_missing": N, "total_upcoming": N}
_written_at: datetime | None = None  # when the row it was read from was written
_calendar_cache: dict = {}   # {"YYYY-MM": [...items...]}
_scan_guard = asyncio.Lock()
_launched: asyncio.Task | None = None  # the last scan a page asked for
_scan_meta = {
    "running": False,
    "mode": "",
    "started_at": None,
    "finished_at": None,
    "error": None,
}


def set_cache(data: dict | None) -> None:
    global _cache, _written_at
    _cache, _written_at = data, None


def get_cache() -> dict | None:
    return _cache


async def _load_from_db(db: AsyncSession) -> dict | None:
    """The copy in memory, unless another process has written the row since: the worker scans, the web
    server shows."""
    global _cache, _written_at
    scan = WatchlistScan.scan_key == SCAN_RESULTS_KEY
    if _cache and await db.scalar(select(WatchlistScan.updated_at).where(scan)) == _written_at:
        return _cache
    row = (await db.execute(select(WatchlistScan.data, WatchlistScan.updated_at).where(scan))).first()
    _cache, _written_at = None, row.updated_at if row else None
    if row and row.data:
        try:
            _cache = json.loads(row.data)
        except Exception:  # noqa: S110 -- intentional best-effort fallback, silently degrades to default behaviour
            pass
    return _cache


async def ensure_cache_loaded(db: AsyncSession) -> None:
    """Load the cache from the DB if it is not already in memory."""
    await _load_from_db(db)


async def get_scan_results(db: AsyncSession) -> dict:
    """Return the latest scan results (from cache or DB)."""
    data = await _load_from_db(db)
    if data:
        return data
    return {"series": [], "total_missing": 0, "total_upcoming": 0, "scan_time": 0}


def get_scan_status() -> dict:
    """Return the cache summary without hitting the DB."""
    base = {
        "running": is_scanning(),
        "mode": _scan_meta["mode"],
        "started_at": _scan_meta["started_at"],
        "finished_at": _scan_meta["finished_at"],
        "error": _scan_meta["error"],
    }
    if not _cache:
        return {**base, "ready": False, "total_missing": 0, "total_upcoming": 0}
    return {
        **base,
        "ready": True,
        "total_missing": _cache.get("total_missing", 0),
        "total_upcoming": _cache.get("total_upcoming", 0),
        "series_count": len(_cache.get("series", [])),
    }


def invalidate_calendar_cache() -> None:
    """Empty the in-memory calendar cache (after adding/removing a tracked item)."""
    _calendar_cache.clear()


def is_scanning() -> bool:
    """From the moment a page asks for a scan, which only starts a moment later."""
    return _scan_meta["running"] or (_launched is not None and not _launched.done())


def launch(scan: Coroutine) -> None:
    """Run it apart from the request that asks for it: it outlasts the patience of a proxy."""
    global _launched
    _launched = safe_create_task(scan, name="watchlist.scan")


async def try_start_scan(mode: str) -> bool:
    async with _scan_guard:
        if _scan_meta["running"]:
            return False
        _scan_meta.update(
            running=True,
            mode=mode,
            started_at=datetime.now(timezone.utc).isoformat(),
            finished_at=None,
            error=None,
        )
        return True


def finish_scan(*, error: str | None = None) -> None:
    _scan_meta.update(
        running=False,
        finished_at=datetime.now(timezone.utc).isoformat(),
        error=error,
    )

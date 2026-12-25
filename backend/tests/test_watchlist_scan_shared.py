"""The worker runs the daily scan of the series, the web server shows it: each has a copy in memory."""
import json

import pytest
from sqlalchemy import delete

from constants.watchlist import SCAN_RESULTS_KEY
from models.watchlist_scans import WatchlistScan
from services.settings import set_watchlist_data
from services.watchlist_scanner import _state, get_scan_results


@pytest.fixture(autouse=True)
def _nothing_in_memory():
    _state.set_cache(None)
    yield
    _state.set_cache(None)


async def _scanned_elsewhere(db, missing: int) -> dict:
    """Written by the other process: nothing here is told."""
    scan = {"series": [{"tmdb_id": 1, "missing_count": missing}], "total_missing": missing}
    await set_watchlist_data(db, SCAN_RESULTS_KEY, json.dumps(scan))
    return scan


async def test_a_scan_the_worker_has_just_made_is_served(db_session):
    first = await _scanned_elsewhere(db_session, 1)
    assert await get_scan_results(db_session) == first

    second = await _scanned_elsewhere(db_session, 2)
    assert await get_scan_results(db_session) == second
    # Read again only when it was written since.
    assert await get_scan_results(db_session) is await get_scan_results(db_session)


async def test_a_scan_gone_from_the_database_is_no_longer_served(db_session):
    """A backup made before the first one, restored by the other process."""
    await _scanned_elsewhere(db_session, 1)
    await get_scan_results(db_session)

    await db_session.execute(delete(WatchlistScan))
    await db_session.commit()

    assert (await get_scan_results(db_session))["series"] == []

"""The repair routine that replays library resolution over rows already stored.

A row whose library is a sub-folder, a slug or nothing at all is asked again; a row that
already names a real library is left alone. The manual path also reports what it found,
row by row, so an admin can see why one could not be mapped.
"""
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select

from models.playback_stats import LibraryCache, PlaybackSession
from services.stats_aggregator.libraries import repair_library_names
from services.stats_collector._cache import _item_lib_cache
from tests._stats_library_helpers import _session

SOURCE = "services.stats_aggregator.libraries._repair.get_active_media_source"
ADMIN_ID = "services.stats_collector._emby_admin_user_id"
ANCESTORS = "services.stats_collector._fetch_ancestors"
EMBY = {"source": "emby", "url": "http://emby", "api_key": "k"}


@pytest.fixture(autouse=True)
def _clear_lib_cache():
    """The resolver's in-memory cache is module-global — isolate every test."""
    _item_lib_cache.clear()
    yield
    _item_lib_cache.clear()


@pytest.mark.asyncio
async def test_repair_reresolves_only_non_library_rows(db_session):
    """Rows on a sub-folder/slug or NULL are re-resolved; valid rows untouched."""
    db_session.add(LibraryCache(lib_id="1", name="Movies", collection_type="movies"))
    db_session.add(_session("k1", "i1", "Movies"))      # real library → left alone
    db_session.add(_session("k2", "i2", "Sub-folder"))  # folder → re-resolve
    db_session.add(_session("k3", "i3", None))          # missing → re-resolve
    await db_session.commit()

    with patch(SOURCE, AsyncMock(return_value=EMBY)), \
            patch(ADMIN_ID, AsyncMock(return_value="admin-1")), \
            patch(ANCESTORS, AsyncMock(
                return_value=[{"Type": "CollectionFolder", "Name": "Movies"}])) as fetch:
        result = await repair_library_names(db_session)

    assert result["candidates"] == 2
    assert result["migrated"] == 2
    assert fetch.await_count == 2  # the valid row is never re-resolved
    assert fetch.await_args.args[3] == "admin-1"  # admin view threaded to the fetch

    by_key = {
        r.session_key: r.library_name
        for r in (await db_session.execute(select(PlaybackSession))).scalars().all()
    }
    assert by_key == {"k1": "Movies", "k2": "Movies", "k3": "Movies"}


@pytest.mark.asyncio
async def test_repair_is_noop_without_active_emby_source(db_session):
    """Fresh install / no media source configured → no work, no error raised."""
    with patch(SOURCE, AsyncMock(return_value=None)):
        result = await repair_library_names(db_session)
    assert result == {"error": "no_active_media_source"}


@pytest.mark.asyncio
async def test_repair_details_report_unresolved_with_ancestry(db_session):
    """Manual repair over a row Emby can't map to a library reports it unresolved
    (not migrated) and exposes the ancestry for diagnosis."""
    db_session.add(LibraryCache(lib_id="1", name="Movies", collection_type="movies"))
    db_session.add(_session("k2", "i2", "Sub-folder"))
    await db_session.commit()

    ancestors = [
        {"Type": "Folder", "Name": "Sub-folder", "Id": "9"},
        {"Type": "Folder", "Name": "root"},
    ]
    with patch(SOURCE, AsyncMock(return_value=EMBY)), \
            patch(ADMIN_ID, AsyncMock(return_value="admin-1")), \
            patch(ANCESTORS, AsyncMock(return_value=ancestors)):
        result = await repair_library_names(db_session, collect_details=True)

    assert result["migrated"] == 0
    assert result["unresolved"] == 1
    detail = result["details"][0]
    assert detail["status"] == "unresolved"
    assert detail["ancestors"] == [
        {"type": "Folder", "name": "Sub-folder"},
        {"type": "Folder", "name": "root"},
    ]


@pytest.mark.asyncio
async def test_repair_details_report_migrated(db_session):
    """Manual repair that finds a real library heals the row and reports migrated."""
    db_session.add(LibraryCache(lib_id="1", name="Movies", collection_type="movies"))
    db_session.add(_session("k2", "i2", "Sub-folder"))
    await db_session.commit()

    ancestors = [{"Type": "CollectionFolder", "Name": "Movies", "Id": "1"}]
    with patch(SOURCE, AsyncMock(return_value=EMBY)), \
            patch(ADMIN_ID, AsyncMock(return_value="admin-1")), \
            patch(ANCESTORS, AsyncMock(return_value=ancestors)):
        result = await repair_library_names(db_session, collect_details=True)

    assert result["migrated"] == 1
    assert result["details"][0]["status"] == "migrated"
    assert result["details"][0]["library_name"] == "Movies"
    row = (await db_session.execute(select(PlaybackSession))).scalar_one()
    assert row.library_name == "Movies"


@pytest.mark.asyncio
async def test_repair_details_report_error(db_session):
    """A per-row Emby failure is caught, counted as error, and surfaced in details."""
    db_session.add(LibraryCache(lib_id="1", name="Movies", collection_type="movies"))
    db_session.add(_session("k2", "i2", "Sub-folder"))
    await db_session.commit()

    with patch(SOURCE, AsyncMock(return_value=EMBY)), \
            patch(ADMIN_ID, AsyncMock(return_value="admin-1")), \
            patch(ANCESTORS, AsyncMock(side_effect=RuntimeError("boom"))):
        result = await repair_library_names(db_session, collect_details=True)

    assert result["errors"] == 1
    assert result["details"][0]["status"] == "error"

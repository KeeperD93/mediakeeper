"""The repair routine that replays library resolution over rows already stored.

A row whose library is a sub-folder, a slug or nothing at all is asked again; a row that
already names a real library is left alone. The manual path also reports what it found,
row by row, so an admin can see why one could not be mapped.
"""
import asyncio
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select

from models.playback_stats import LibraryCache, PlaybackSession
from services.stats_aggregator import _waits
from services.stats_aggregator.libraries import _repair, repair_library_names
from services.stats_collector._cache import _item_lib_cache
from tests._stats_library_helpers import _session

SOURCE = "services.stats_aggregator.libraries._repair.get_active_media_source"
ADMIN_ID = "services.stats_collector._emby_admin_user_id"
ANCESTORS = "services.stats_collector._fetch_ancestors"
EMBY = {"source": "emby", "url": "http://emby", "api_key": "k"}
IN_MOVIES = [{"Type": "CollectionFolder", "Name": "Movies", "Id": "1"}]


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


@contextmanager
def _asking(ancestors):
    """The media server says of each title what ``ancestors`` does. Yields the titles asked about."""
    asked = []

    async def ask(item_id, *_):
        asked.append(item_id)
        return await ancestors(item_id)
    with patch(SOURCE, AsyncMock(return_value=EMBY)), patch(ADMIN_ID, AsyncMock(return_value="admin-1")), patch(ANCESTORS, ask):
        yield asked


async def _where(db) -> dict[str, str | None]:
    return dict((await db.execute(select(PlaybackSession.session_key, PlaybackSession.library_name))).all())


@pytest.mark.asyncio
async def test_a_title_is_asked_about_once_whatever_its_plays(db_session):
    db_session.add(LibraryCache(lib_id="1", name="Movies", collection_type="movies"))
    db_session.add(LibraryCache(lib_id="2", name="Archives", collection_type="movies"))
    db_session.add_all(_session(f"k{n}", "seen often", "Sub-folder" if n % 2 else None) for n in range(4))
    db_session.add_all([_session("before", "seen often", "Archives"), _session("gone 1", "gone", "Films"), _session("gone 2", "gone", None)])
    await db_session.commit()

    async def ancestors(item_id):
        assert not db_session.in_transaction()  # It can take minutes: nobody else waits for its connection.
        return IN_MOVIES if item_id == "seen often" else []
    with _asking(ancestors) as asked:
        result = await repair_library_names(db_session, collect_details=True)

    assert asked == ["seen often", "gone"]
    assert await _where(db_session) == {f"k{n}": "Movies" for n in range(4)} | {"before": "Archives", "gone 1": "Films", "gone 2": None}
    assert (result["candidates"], result["migrated"], result["unresolved"], result["errors"]) == (6, 4, 2, 0)
    assert [detail["status"] for detail in result["details"]] == ["migrated"] * 4 + ["unresolved"] * 2


@pytest.mark.asyncio
async def test_a_title_the_media_server_no_longer_has_is_asked_about_less_and_less(db_session, monkeypatch):
    db_session.add(LibraryCache(lib_id="1", name="Movies", collection_type="movies"))
    db_session.add(_session("k1", "gone", "Films"))
    await db_session.commit()
    hours = []

    async def nowhere(_):
        return []
    with _asking(nowhere) as asked:
        for hour in range(100):
            monkeypatch.setattr(_waits, "time", SimpleNamespace(monotonic=lambda hour=hour: hour * 3600))
            asked.clear()
            await repair_library_names(db_session)
            hours += [hour] * len(asked)
        assert hours == [0, 1, 3, 7, 15, 31, 55, 79]  # Once a day in the end.

        await repair_library_names(db_session, collect_details=True)
        assert asked == ["gone"]  # Somebody asks for it by hand.


@pytest.mark.asyncio
async def test_a_silent_media_server_makes_no_title_wait(db_session, monkeypatch):
    """It says nothing of them: they are placed as soon as it is back."""
    db_session.add(LibraryCache(lib_id="1", name="Movies", collection_type="movies"))
    db_session.add(_session("k1", "i1", "Sub-folder"))
    await db_session.commit()
    back_at = 16

    async def silent(_):
        return IN_MOVIES if hour == back_at else None
    with _asking(silent):
        for hour in range(back_at + 1):
            monkeypatch.setattr(_waits, "time", SimpleNamespace(monotonic=lambda hour=hour: hour * 3600))
            result = await repair_library_names(db_session)
            assert (result["errors"], result["migrated"]) == ((0, 1) if hour == back_at else (1, 0))

    assert await _where(db_session) == {"k1": "Movies"}


@pytest.mark.asyncio
async def test_what_was_learnt_before_a_restart_is_kept(db_session, monkeypatch):
    monkeypatch.setattr(_repair, "_WRITTEN_AT_ONCE", 2)
    db_session.add(LibraryCache(lib_id="1", name="Movies", collection_type="movies"))
    db_session.add_all(_session(f"k{n}", f"i{n}", None) for n in range(4))
    await db_session.commit()

    async def ancestors(item_id):
        if item_id == "i3":
            raise asyncio.CancelledError
        return IN_MOVIES
    with _asking(ancestors), pytest.raises(asyncio.CancelledError):
        await repair_library_names(db_session)
    await db_session.rollback()

    assert await _where(db_session) == {"k0": "Movies", "k1": "Movies", "k2": None, "k3": None}

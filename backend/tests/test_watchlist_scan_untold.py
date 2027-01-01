"""What the scan of the series keeps of the last one, when TMDB or the media server says nothing of a series."""
import json
import time
from types import SimpleNamespace

import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.watchlist import SCAN_RESULTS_KEY
from core.database import engine
from models.library_title import LibraryTitle
from services.settings import get_watchlist_data, set_watchlist_data
from services.watchlist_scanner import _analyze as analyze_mod
from services.watchlist_scanner import (
    _state,
    _tmdb,
    full_scan,
    get_scan_results,
    incremental_scan,
)
from services.watchlist_scanner import scan as scan_mod
from services.watchlist_scanner._tmdb import TmdbSilent
from tests._postgres_database import needs_postgres
from tests._trophy_inventory_helpers import held_episode, shelve

YESTERDAY = 1_700_000_000.0


@pytest.fixture(autouse=True)
def _nothing_in_memory():
    _state.set_cache(None)
    _state.finish_scan()
    yield
    _state.set_cache(None)
    _state.finish_scan()


def _entry(number: int, **fields) -> dict:
    """A series that lacks one episode, still to come."""
    return {"tmdb_id": number, "series_id": f"s{number}", "missing_count": 0, "upcoming_count": 1, "seasons": [
        {"season": 1, "episodes": [{"episode": 1, "air_date": "2040-01-01", "status": "upcoming"}]},
    ], **fields}


@pytest.fixture
async def world(db_session, monkeypatch):
    """Three series, all in the libraries and in last night's scan. ``lists``: what the media server names tonight.
    ``tells``: what is found of each, nothing when it is not there."""
    await shelve(db_session, *(held_episode(1, series=f"Test Series {n}", tmdb_id=n) for n in (1, 2, 3)))
    await set_watchlist_data(db_session, SCAN_RESULTS_KEY, json.dumps({
        "series": [_entry(n) for n in (1, 2, 3)], "total_missing": 0, "total_upcoming": 3,
        "scan_time": YESTERDAY, "told_at": YESTERDAY,
    }))

    class World:
        lists = (1, 2, 3)
        tells: dict[int, dict | None] = {}

    async def series(_db, _library_id="", *, strict=False):
        return [{"Id": f"s{n}", "Name": f"Test Series {n}", "ProviderIds": {"Tmdb": str(n)}} for n in World.lists]

    async def one(_db, item):
        number = int(item["ProviderIds"]["Tmdb"])
        if number not in World.tells:
            raise TmdbSilent
        return World.tells[number]

    async def none_there(_db, _series_id, **_):
        return {}

    monkeypatch.setattr(scan_mod, "_get_all_emby_series", series)
    monkeypatch.setattr(scan_mod, "_get_emby_episodes", none_there)
    monkeypatch.setattr(scan_mod, "_analyze_one", one)
    monkeypatch.setattr(analyze_mod, "_analyze_one", one)
    yield World
    World.lists, World.tells = (1, 2, 3), {}


def _numbers(scan: dict, key: str = "series") -> set[int]:
    return {one["tmdb_id"] for one in scan[key]}


async def test_a_series_tmdb_is_silent_about_stays_as_it_was(db_session, world):
    """One it knows complete goes, one that lacks more is replaced."""
    world.tells = {1: None, 2: _entry(2, missing_count=4)}
    scan = await full_scan(db_session)

    assert {one["tmdb_id"]: one["missing_count"] for one in scan["series"]} == {2: 4, 3: 0}
    assert (scan["total_missing"], scan["total_upcoming"], scan["away"]) == (4, 2, [])
    assert (abs(scan["told_at"] - time.time()) < 60, scan["told"]) == (True, [1, 2])
    assert json.loads(await get_watchlist_data(db_session, SCAN_RESULTS_KEY)) == scan


async def test_a_night_nobody_answered_says_when_somebody_last_did(db_session, world):
    scan = await full_scan(db_session)

    assert _numbers(scan) == {1, 2, 3}
    assert scan["told_at"] == YESTERDAY < scan["scan_time"]


@pytest.mark.parametrize("scan_series", [full_scan, incremental_scan])
async def test_a_series_no_longer_listed_leaves_the_page_and_is_kept_apart(db_session, world, scan_series):
    """Removed, or its disk off: only the libraries can say, in a week."""
    world.lists, world.tells = (1,), {1: _entry(1)}
    for _ in range(2):
        scan = await scan_series(db_session)
        assert (_numbers(scan), _numbers(scan, "away")) == ({1}, {2, 3})
        assert scan["total_upcoming"] == 1

    world.lists = (1, 2)
    scan = await scan_series(db_session)
    assert (_numbers(scan), _numbers(scan, "away")) == ({1, 2}, {3})


@pytest.mark.parametrize("scan_series", [full_scan, incremental_scan])
async def test_a_media_server_that_lists_nothing_empties_no_page(db_session, world, scan_series):
    world.lists = ()
    scan = await scan_series(db_session)
    assert (_numbers(scan), scan["away"], scan["told_at"]) == ({1, 2, 3}, [], YESTERDAY)


async def test_what_the_libraries_no_longer_hold_is_forgotten(db_session, world):
    await db_session.execute(delete(LibraryTitle).where(LibraryTitle.tmdb_id == 2))
    world.lists = ()
    assert _numbers(await full_scan(db_session)) == {1, 3}


async def test_what_is_kept_apart_is_not_sent_to_the_page(db_session, world, authed_client):
    world.lists, world.tells = (1,), {1: _entry(1)}
    await full_scan(db_session)
    assert (await get_scan_results(db_session))["away"]

    shown = (await authed_client.get("/api/watchlist/scan")).json()
    assert _numbers(shown) == {1}
    assert "away" not in shown


async def test_a_number_that_is_none_stops_no_scan(db_session, world, monkeypatch):
    async def series(_db, _library_id="", *, strict=False):
        return [{"Id": "s9", "Name": "Test Series 9", "ProviderIds": {"Tmdb": "tt9"}}]

    monkeypatch.setattr(scan_mod, "_get_all_emby_series", series)
    assert _numbers(await incremental_scan(db_session)) == {1, 2, 3}


async def test_an_episode_that_came_while_tmdb_is_silent_lacks_no_more(db_session, world, monkeypatch):
    """The media server answers: it alone tells what is there."""
    async def there(_db, series_id, **_):
        return {(1, 1): []} if series_id == "s1" else {}

    monkeypatch.setattr(scan_mod, "_get_emby_episodes", there)
    scan = await full_scan(db_session)
    assert (_numbers(scan, "series"), scan["total_upcoming"]) == ({2, 3}, 2)


async def test_the_button_leaves_the_scan_the_worker_finished_meanwhile(db_session, world, monkeypatch):
    """It started from the one before, and never asks TMDB about a series it knows."""
    tonight = {"series": [_entry(1, upcoming_count=5)], "told": [1], "total_missing": 0, "total_upcoming": 5, "told_at": YESTERDAY + 86400}

    async def meanwhile(db, _series_id, **_):
        await set_watchlist_data(db, SCAN_RESULTS_KEY, json.dumps(tonight))
        return {}

    monkeypatch.setattr(scan_mod, "_get_emby_episodes", meanwhile)
    assert await incremental_scan(db_session) == tonight
    assert await get_scan_results(db_session) == tonight


@needs_postgres
async def test_no_series_is_lost_while_the_first_opens_the_connection(db_session, world, monkeypatch):
    """A worker that has just started: each of them reads the settings, on the session of the scan."""
    async def one(db, item):
        await db.scalar(select(1))
        return _entry(int(item["ProviderIds"]["Tmdb"]))

    monkeypatch.setattr(analyze_mod, "_analyze_one", one)
    world.lists = range(1, 40)
    await db_session.commit()
    async with AsyncSession(engine) as own:
        assert _numbers(await full_scan(own), "series") == set(world.lists)


@pytest.mark.parametrize(("status", "is_an_answer"), [(200, True), (404, True), (401, False), (429, False), (504, False), (None, False)])
@pytest.mark.parametrize("ask", [lambda db, **how: _tmdb._tmdb_series(db, 1, **how), lambda db, **how: _tmdb._tmdb_season(db, 1, 1, **how)])
async def test_only_a_strict_reader_hears_that_tmdb_is_silent(db_session, monkeypatch, ask, status, is_an_answer):
    """``None``: no key was ever typed in."""
    async def key(_db):
        return "k" if status else ""

    async def get(url, **_):
        return SimpleNamespace(status_code=status, json=lambda: {"id": 1})

    monkeypatch.setattr(_tmdb, "_get_tmdb_key", key)
    monkeypatch.setattr(_tmdb, "get_external_client", lambda: SimpleNamespace(get=get))
    monkeypatch.setattr(_tmdb, "_tmdb_series_cache", {})
    monkeypatch.setattr(_tmdb, "_tmdb_season_cache", {})
    found = {"id": 1} if status == 200 else None

    assert await ask(db_session) == found
    if is_an_answer:
        assert await ask(db_session, strict=True) == found
    else:
        with pytest.raises(TmdbSilent):
            await ask(db_session, strict=True)

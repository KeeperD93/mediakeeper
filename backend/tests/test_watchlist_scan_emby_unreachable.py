"""Watchlist scan: an unreachable Emby must never be read as "nothing to see".

The Emby helpers answer with an empty list or dict on every failure, which
suits the callers that merely degrade. The scan persists what it reads, so
for it the two cases differ: taking a failed request for an empty library
stores "0 series" over the saved results and empties the Manquants screen
until someone runs a scan by hand. ``strict=True`` therefore makes the
helpers raise, and both scan paths leave the stored results untouched.
"""
import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker

from constants.emby_errors import EMBY_NOT_CONFIGURED, EMBY_UNREACHABLE
from services.settings import get_watchlist_data, set_watchlist_data
from services.watchlist_scanner import _state
from services.watchlist_scanner import scan as scan_mod
from services.watchlist_scanner._emby import (
    EmbyUnavailable,
    _get_all_emby_series,
    _get_emby_episodes,
)
from services.watchlist_scanner._stamp import stamp_episodes
from tests._session_tokens import session_token

_EMBY_CONFIG = ("http://emby.test", "secret")


@pytest.fixture(autouse=True)
def _clean_scanner_state():
    """The scan cache is a module global: never leak one test into the next."""
    _state.set_cache(None)
    _state.finish_scan()
    yield
    _state.set_cache(None)
    _state.finish_scan()


def _client(*, payload=None, status: int = 200, raises: Exception | None = None):
    if raises is not None:
        return SimpleNamespace(get=AsyncMock(side_effect=raises))
    response = SimpleNamespace(status_code=status, json=lambda: payload or {})
    return SimpleNamespace(get=AsyncMock(return_value=response))


def _patch_emby(client):
    return (
        patch("services.watchlist_scanner._emby._get_emby_config",
              new=AsyncMock(return_value=_EMBY_CONFIG)),
        patch("services.watchlist_scanner._emby.get_internal_client", return_value=client),
    )


def _stored_payload(missing: int = 120) -> dict:
    """A healthy previous scan, the thing a failed scan must not overwrite."""
    return {
        "series": [{
            "tmdb_id": 111,
            "series_id": "emby-1",
            "name": "Test Movie",
            "missing_count": missing,
            "upcoming_count": 0,
            "seasons": [{
                "season": 1,
                "name": "Season 1",
                "episode_count_tmdb": missing,
                "episode_count_emby": 0,
                "all_present": False,
                "episodes": [
                    {"episode": n, "name": f"Ep {n}", "air_date": "2020-01-01",
                     "status": "missing"}
                    for n in range(1, missing + 1)
                ],
            }],
        }],
        "total_missing": missing,
        "total_upcoming": 0,
        "scan_time": 1_700_000_000.0,
    }


def _own_sessions(monkeypatch, db) -> None:
    """The scan a page asks for opens its own: on the database of the test."""
    monkeypatch.setattr(scan_mod, "AsyncSessionLocal", async_sessionmaker(db.bind, expire_on_commit=False))


async def _seed_previous_scan(db) -> dict:
    payload = _stored_payload()
    await set_watchlist_data(db, "scan_results", json.dumps(payload))
    _state.set_cache(payload)
    return payload


# --- The helpers: failure vs emptiness -------------------------------------

@pytest.mark.asyncio
async def test_series_list_raises_in_strict_mode_when_the_request_fails(db_session):
    cfg, http = _patch_emby(_client(raises=httpx.ConnectError("down")))
    with cfg, http, pytest.raises(EmbyUnavailable) as err:
        await _get_all_emby_series(db_session, strict=True)

    assert err.value.code == EMBY_UNREACHABLE


@pytest.mark.asyncio
async def test_series_list_raises_in_strict_mode_on_a_refused_answer(db_session):
    cfg, http = _patch_emby(_client(status=503))
    with cfg, http, pytest.raises(EmbyUnavailable) as err:
        await _get_all_emby_series(db_session, strict=True)

    assert err.value.code == EMBY_UNREACHABLE


@pytest.mark.asyncio
async def test_series_list_raises_in_strict_mode_when_emby_is_not_configured(db_session):
    with patch("services.watchlist_scanner._emby._get_emby_config",
               new=AsyncMock(return_value=None)), pytest.raises(EmbyUnavailable) as err:
        await _get_all_emby_series(db_session, strict=True)

    assert err.value.code == EMBY_NOT_CONFIGURED


@pytest.mark.asyncio
async def test_series_list_keeps_its_empty_answer_for_the_other_callers(db_session):
    """The calendar and the portal degrade on their own: do not break them."""
    cfg, http = _patch_emby(_client(raises=httpx.ConnectError("down")))
    with cfg, http:
        assert await _get_all_emby_series(db_session) == []


@pytest.mark.asyncio
async def test_an_empty_library_is_not_a_failure(db_session):
    cfg, http = _patch_emby(_client(payload={"Items": []}))
    with cfg, http:
        assert await _get_all_emby_series(db_session, strict=True) == []


@pytest.mark.asyncio
async def test_episodes_raise_in_strict_mode_but_stay_empty_otherwise(db_session):
    cfg, http = _patch_emby(_client(status=500))
    with cfg, http, pytest.raises(EmbyUnavailable) as err:
        await _get_emby_episodes(db_session, "emby-1", strict=True)
    assert err.value.code == EMBY_UNREACHABLE

    cfg, http = _patch_emby(_client(status=500))
    with cfg, http:
        assert await _get_emby_episodes(db_session, "emby-1") == {}


# --- The scans: the stored results survive ---------------------------------

@pytest.mark.asyncio
async def test_full_scan_keeps_the_stored_results_when_emby_is_down(db_session, monkeypatch):
    previous = await _seed_previous_scan(db_session)

    async def _refuse(db, library_id="", *, strict=False):
        raise EmbyUnavailable(EMBY_UNREACHABLE)

    monkeypatch.setattr(scan_mod, "_get_all_emby_series", _refuse)

    with pytest.raises(EmbyUnavailable):
        await scan_mod.full_scan(db_session)

    stored = json.loads(await get_watchlist_data(db_session, "scan_results"))
    assert stored == previous
    assert _state.get_cache() == previous
    assert _state.get_scan_status()["error"] == EMBY_UNREACHABLE


@pytest.mark.asyncio
async def test_incremental_scan_keeps_the_stored_results_when_emby_is_down(db_session, monkeypatch):
    previous = await _seed_previous_scan(db_session)

    async def _refuse(db, library_id="", *, strict=False):
        raise EmbyUnavailable(EMBY_UNREACHABLE)

    monkeypatch.setattr(scan_mod, "_get_all_emby_series", _refuse)

    with pytest.raises(EmbyUnavailable):
        await scan_mod.incremental_scan(db_session)

    stored = json.loads(await get_watchlist_data(db_session, "scan_results"))
    assert stored == previous
    assert _state.get_cache() == previous
    assert _state.get_scan_status()["error"] == EMBY_UNREACHABLE


@pytest.mark.asyncio
async def test_a_really_empty_library_is_still_stored(db_session, monkeypatch):
    """Emby answered, it just holds no series: that result must be saved."""
    await _seed_previous_scan(db_session)

    async def _nothing(db, library_id="", *, strict=False):
        return []

    monkeypatch.setattr(scan_mod, "_get_all_emby_series", _nothing)

    result = await scan_mod.full_scan(db_session)

    assert result["series"] == []
    stored = json.loads(await get_watchlist_data(db_session, "scan_results"))
    assert stored["series"] == []
    assert stored["total_missing"] == 0
    assert _state.get_scan_status()["error"] is None


@pytest.mark.asyncio
async def test_the_background_scan_swallows_the_outage_without_a_stack_trace(db_session, monkeypatch, caplog):
    """An unreachable Emby is routine: a warning, not an error with a traceback."""
    await _seed_previous_scan(db_session)

    async def _refuse(db):
        raise EmbyUnavailable(EMBY_UNREACHABLE)

    monkeypatch.setattr(scan_mod, "incremental_scan", _refuse)
    _own_sessions(monkeypatch, db_session)

    with caplog.at_level("WARNING"):
        await scan_mod.run_background_scan()

    warnings = [r for r in caplog.records if r.levelname == "WARNING"]
    assert any(EMBY_UNREACHABLE in r.getMessage() for r in warnings)
    assert not [r for r in caplog.records if r.levelname == "ERROR"]


# --- The route: the code the screen reads ----------------------------------

def _csrf_headers(client):
    return {"x-csrf-token": client.cookies.get("mk_csrf", ""), "origin": "http://test"}


async def _admin_client(raw_client, admin_user):
    raw_client.cookies.set(
        "mk_token", session_token(admin_user.username, "admin"),
    )
    await raw_client.get("/api/auth/me")
    return raw_client


@pytest.mark.asyncio
@pytest.mark.parametrize("route", ["/api/watchlist/scan/refresh", "/api/watchlist/scan/full"])
async def test_the_screen_reads_why_the_scan_it_asked_for_stopped(raw_client, admin_user, db_session, monkeypatch, route):
    """The toast reads this code: pin it, or the screen quietly goes generic."""
    client = await _admin_client(raw_client, admin_user)
    _own_sessions(monkeypatch, db_session)
    asked, answers = asyncio.Event(), asyncio.Event()

    async def out_of_reach(*_, **__):
        asked.set()
        await answers.wait()
        raise EmbyUnavailable(EMBY_UNREACHABLE)
    monkeypatch.setattr(scan_mod, "_get_all_emby_series", out_of_reach)

    async def status() -> dict:
        return (await client.get("/api/watchlist/scan/status")).json()

    # Answered while the media server is still being asked: a proxy waits for a minute or so.
    async with asyncio.timeout(10):
        assert (await client.post(route, headers=_csrf_headers(client))).json() == {"success": True}
        assert (await status())["running"] is True
        await asked.wait()
        again = await client.post(route, headers=_csrf_headers(client))
        assert (again.status_code, again.json()["detail"]) == (409, "scan_already_running")
        answers.set()
        await _state._launched

    ended = await status()
    assert (ended["running"], ended["error"]) == (False, EMBY_UNREACHABLE)
    assert ended["finished_at"]


@pytest.mark.asyncio
async def test_the_scan_asked_by_a_page_runs_where_the_pages_are_served(raw_client, admin_user, db_session, monkeypatch):
    """That process has no background tasks: nothing they prepare is there for the scan to use."""
    client = await _admin_client(raw_client, admin_user)
    _own_sessions(monkeypatch, db_session)
    before = (await _seed_previous_scan(db_session))["scan_time"]
    monkeypatch.setattr(scan_mod, "_get_all_emby_series", AsyncMock(return_value=[]))

    assert (await client.post("/api/watchlist/scan/refresh", headers=_csrf_headers(client))).status_code == 200
    await _state._launched

    ended = (await client.get("/api/watchlist/scan/status")).json()
    assert (ended["running"], ended["error"], bool(ended["finished_at"])) == (False, None, True)
    assert (await client.get("/api/watchlist/scan")).json()["scan_time"] > before


# --- The incremental re-stamping, until now uncovered ----------------------

def _season(*episodes: dict) -> dict:
    return {"season": 1, "name": "Season 1", "episode_count_tmdb": len(episodes),
            "episode_count_emby": 0, "all_present": False, "episodes": list(episodes)}


def test_restamping_sorts_present_missing_and_upcoming_episodes():
    cached = {"seasons": [_season(
        {"episode": 1, "name": "Ep 1", "air_date": "2020-01-01", "status": "missing"},
        {"episode": 2, "name": "Ep 2", "air_date": "2020-02-01", "status": "present",
         "audio_languages": ["FR"]},
        {"episode": 3, "name": "Ep 3", "air_date": "2099-01-01", "status": "missing"},
    )]}
    # Emby holds episode 1 (two dubs) and episode 2 (no audio stream reported).
    emby = {(1, 1): ["FR", "EN"], (1, 2): []}

    missing, upcoming = stamp_episodes(cached, emby, "2026-12-16")

    episodes = cached["seasons"][0]["episodes"]
    assert [e["status"] for e in episodes] == ["present", "present", "upcoming"]
    assert episodes[0]["audio_languages"] == ["FR", "EN"]
    # Emby no longer reports a track for episode 2: the stale tag goes away.
    assert "audio_languages" not in episodes[1]
    assert (missing, upcoming) == (0, 1)
    assert cached["seasons"][0]["all_present"] is False
    assert cached["seasons"][0]["episode_count_emby"] == 2


def test_restamping_counts_an_aired_episode_emby_lost_as_missing():
    cached = {"seasons": [_season(
        {"episode": 1, "name": "Ep 1", "air_date": "2020-01-01", "status": "present",
         "audio_languages": ["FR"]},
    )]}

    missing, upcoming = stamp_episodes(cached, {}, "2026-12-16")

    episode = cached["seasons"][0]["episodes"][0]
    assert episode["status"] == "missing"
    assert "audio_languages" not in episode
    assert (missing, upcoming) == (1, 0)
    assert cached["seasons"][0]["episode_count_emby"] == 0


def test_restamping_marks_a_fully_present_season():
    cached = {"seasons": [_season(
        {"episode": 1, "name": "Ep 1", "air_date": "2020-01-01", "status": "missing"},
    )]}

    missing, upcoming = stamp_episodes(cached, {(1, 1): ["FR"]}, "2026-12-16")

    assert (missing, upcoming) == (0, 0)
    assert cached["seasons"][0]["all_present"] is True
    assert cached["seasons"][0]["episode_count_emby"] == 1


def test_indexing_emby_items_skips_the_ones_without_a_tmdb_id():
    items = [
        {"Id": "a", "ProviderIds": {"Tmdb": "42"}},
        {"Id": "b", "ProviderIds": {}},
        {"Id": "c"},
    ]

    assert scan_mod._by_tmdb_id(items) == {42: items[0]}

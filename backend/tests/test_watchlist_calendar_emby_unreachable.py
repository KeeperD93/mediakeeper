"""The release calendar and the library list: a silent Emby is not "nothing to see".

Both used to answer an empty list on every failure. The calendar stores what it reads,
so a mute Emby produced a month with series missing from it and kept that month in
cache; the library list presented itself as "you have no library at all". Both now ask
in strict mode, and the routes name the outage to the screen.

An instance with no media server configured is another thing: the calendar keeps
building from the tracked series, which come from TMDB alone.
"""
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from constants.emby_errors import EMBY_NOT_CONFIGURED, EMBY_UNREACHABLE
from constants.watchlist import CALENDAR_KEY_PREFIX
from core.security import create_access_token
from services.settings import get_watchlist_data
from services.watchlist_scanner import _state
from services.watchlist_scanner._emby import EmbyUnavailable, get_series_libraries
from services.watchlist_scanner.calendar import get_calendar, refresh_calendar_month

_EMBY_CONFIG = ("http://emby.test", "secret")
_MONTH = (2026, 5)
_MONTH_KEY = f"{CALENDAR_KEY_PREFIX}2026-05"


@pytest.fixture(autouse=True)
def _clean_calendar_cache():
    """The month cache is a module global: never leak one test into the next."""
    _state._calendar_cache.clear()
    yield
    _state._calendar_cache.clear()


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


@pytest.mark.asyncio
@pytest.mark.parametrize("client, code", [
    (_client(raises=RuntimeError("connection refused")), EMBY_UNREACHABLE),
    (_client(status=401), EMBY_UNREACHABLE),
])
async def test_the_library_list_raises_in_strict_mode_when_emby_does_not_answer(
    db_session, client, code,
):
    config, http = _patch_emby(client)
    with config, http, pytest.raises(EmbyUnavailable) as caught:
        await get_series_libraries(db_session, strict=True)
    assert caught.value.code == code


@pytest.mark.asyncio
async def test_the_library_list_raises_in_strict_mode_when_emby_is_not_configured(db_session):
    with patch("services.watchlist_scanner._emby._get_emby_config", new=AsyncMock(return_value=None)):
        with pytest.raises(EmbyUnavailable) as caught:
            await get_series_libraries(db_session, strict=True)
    assert caught.value.code == EMBY_NOT_CONFIGURED


@pytest.mark.asyncio
async def test_the_library_list_keeps_its_empty_answer_for_the_other_callers(db_session):
    config, http = _patch_emby(_client(raises=RuntimeError("connection refused")))
    with config, http:
        assert await get_series_libraries(db_session) == []


@pytest.mark.asyncio
async def test_an_instance_with_no_series_library_is_not_a_failure(db_session):
    """An answer holding only movie libraries is a real answer, not an outage."""
    config, http = _patch_emby(_client(payload=[{"ItemId": "1", "Name": "Films",
                                                 "CollectionType": "movies"}]))
    with config, http:
        assert await get_series_libraries(db_session, strict=True) == []


@pytest.mark.asyncio
@pytest.mark.parametrize("build", [get_calendar, refresh_calendar_month])
async def test_a_month_is_not_stored_when_emby_did_not_answer(db_session, build):
    """A month read from a mute Emby would hold only the tracked series, and the cache
    would hand that back for an hour: the outage goes through instead."""
    config, http = _patch_emby(_client(raises=RuntimeError("connection refused")))
    with config, http, patch("services.watchlist_scanner.calendar._get_tmdb_key",
                             new=AsyncMock(return_value="tmdb-key")):
        with pytest.raises(EmbyUnavailable) as caught:
            await build(db_session, *_MONTH)

    assert caught.value.code == EMBY_UNREACHABLE
    assert await get_watchlist_data(db_session, _MONTH_KEY) == ""
    assert "2026-05" not in _state._calendar_cache


@pytest.mark.asyncio
async def test_a_month_still_builds_when_no_media_server_is_configured(db_session):
    """Tracked series come from TMDB alone: an instance without Emby keeps its calendar."""
    with patch("services.watchlist_scanner._emby._get_emby_config", new=AsyncMock(return_value=None)), \
         patch("services.watchlist_scanner.calendar._get_tmdb_key", new=AsyncMock(return_value="tmdb-key")), \
         patch("services.watchlist_tracking.get_tracked", new=AsyncMock(return_value=[])):
        items = await get_calendar(db_session, *_MONTH)

    assert items == []
    assert json.loads(await get_watchlist_data(db_session, _MONTH_KEY)) == []


def _csrf_headers(client):
    return {"x-csrf-token": client.cookies.get("mk_csrf", ""), "origin": "http://test"}


async def _admin_client(raw_client, admin_user):
    raw_client.cookies.set(
        "mk_token", create_access_token({"sub": admin_user.username, "scope": "admin"}),
    )
    await raw_client.get("/api/auth/me")
    return raw_client


@pytest.mark.asyncio
@pytest.mark.parametrize("method, route", [
    ("get", "/api/watchlist/libraries"),
    ("get", "/api/watchlist/calendar?year=2026&month=5"),
    ("post", "/api/watchlist/calendar/refresh?year=2026&month=5"),
])
async def test_the_calendar_routes_name_the_outage_to_the_screen(
    raw_client, admin_user, method, route,
):
    """From a mute Emby down to the answer: each route asks in strict mode and the
    screen reads this code to word the refusal. Mocking the service instead would
    leave the strict flag unproven."""
    client = await _admin_client(raw_client, admin_user)
    config, http = _patch_emby(_client(raises=RuntimeError("connection refused")))

    with config, http, patch("services.watchlist_scanner.calendar._get_tmdb_key",
                             new=AsyncMock(return_value="tmdb-key")):
        resp = await (client.post(route, headers=_csrf_headers(client))
                      if method == "post" else client.get(route))

    assert resp.status_code == 503
    assert resp.json()["detail"] == EMBY_UNREACHABLE

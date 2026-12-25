"""What the portal lacks until an administrator gives it: who is told, and that giving it shows at once."""
from unittest.mock import AsyncMock, MagicMock

import pytest

from api.auth._portal import (
    _safe_serialize_portal_ui_flags,
    _serialize_portal_ui_flags,
)
from api.portal.auth import _safe_serialize_ui_flags
from constants.countries import COUNTRY_SETTING
from services.portal import discover_lists
from services.settings import set_setting
from tests._adult_marks_helpers import FILM, tmdb_client
from tests._portal_profile_helpers import PORTAL_COOKIE, make_portal_user, portal_token

_BELL = "/api/system/missing-setup"


async def _set(db, *, key: bool, country: str) -> None:
    if key:
        await set_setting(db, "tmdb.api_key", "test-key")
    await set_setting(db, COUNTRY_SETTING, country)


@pytest.mark.parametrize(("role", "key", "country", "missing"), [
    ("viewer", False, "", ["tmdb_key"]),
    ("moderator", False, "FR", ["tmdb_key"]),
    # What only an administrator can see to is not told to a member.
    ("viewer", True, "", []),
    ("admin", False, "", ["tmdb_key", "country"]),
    ("admin", False, "DE", ["tmdb_key"]),
    ("admin", True, "", ["country"]),
    ("admin", True, "DE", []),
])
async def test_the_portal_says_what_it_lacks(client, db_session, role, key, country, missing):
    await _set(db_session, key=key, country=country)
    user, profile = await make_portal_user(db_session, username="alice", role=role)
    client.cookies.set(PORTAL_COOKIE, portal_token(user.username))

    answer = await client.get("/api/portal/auth/me")

    assert answer.json()["ui"]["missing_setup"] == missing
    # Signing in opens the home on this other block.
    assert (await _serialize_portal_ui_flags(db_session, profile))["missing_setup"] == missing


@pytest.mark.parametrize(("language", "missing"), [(None, ["country"]), ("fr", []), ("en", ["country"])])
async def test_a_country_nobody_gave_is_asked_for_even_when_france_is_in_force(authed_client, db_session, language, missing):
    await set_setting(db_session, "tmdb.api_key", "test-key")
    if language:
        await set_setting(db_session, "portal.default_language", language)

    assert (await authed_client.get(_BELL)).json() == {"missing": missing}


async def test_an_unreadable_setting_makes_nothing_missing():
    unreadable = MagicMock(execute=AsyncMock(side_effect=RuntimeError("down")))
    profile = MagicMock(role="admin", user_id=1)

    for flags in (_safe_serialize_ui_flags, _safe_serialize_portal_ui_flags):
        assert (await flags(unreadable, profile))["missing_setup"] == []


@pytest.mark.parametrize(("key", "country", "missing"), [
    (False, "", ["tmdb_key", "country"]), (True, "DE", []),
])
async def test_the_bell_of_the_administrators_is_told_the_same(authed_client, db_session, key, country, missing):
    await _set(db_session, key=key, country=country)

    assert (await authed_client.get(_BELL)).json() == {"missing": missing}


async def test_the_bell_is_for_administrators(client):
    assert (await client.get(_BELL)).status_code == 401


async def test_a_key_just_given_fills_the_home_at_once(authed_client, db_session, monkeypatch):
    """The empty lists of a portal without a key used to be kept five minutes."""
    tmdb = tmdb_client([FILM])
    monkeypatch.setattr(discover_lists, "get_external_client", lambda: tmdb)
    monkeypatch.setattr(discover_lists, "resolve_runtimes", AsyncMock())
    assert await discover_lists.get_popular_movies(db_session) == []
    tmdb.get.assert_not_awaited()

    saved = await authed_client.post("/api/settings/tools/tmdb", json={"enabled": True, "api_key": "test-key"})

    assert saved.status_code == 200, saved.text
    assert [film["tmdb_id"] for film in await discover_lists.get_popular_movies(db_session)] == [FILM["id"]]

"""The home banner's size rides in the ``ui`` block the portal reads at boot.

The home needs it before any row has answered, to hold the banner's place —
or to hold nothing when the admin turned the banner off. Both payloads that
carry ``ui`` must therefore agree on the field, degraded paths included: the
frontend would otherwise read an absent value and fall back to the default on
an instance that hides the banner.
"""
from unittest.mock import AsyncMock, patch

import pytest

from api.auth._portal import _safe_serialize_portal_ui_flags, _serialize_portal_ui_flags
from api.portal.auth import _safe_serialize_ui_flags
from services.portal.admin import update_portal_settings
from services.portal.admin_settings import HERO_TREND_COUNT_SETTING, PORTAL_SETTING_INTS
from tests._portal_profile_helpers import PORTAL_COOKIE, make_portal_user, portal_token

_ME = "/api/portal/auth/me"
_DEFAULT = PORTAL_SETTING_INTS[HERO_TREND_COUNT_SETTING][0]


@pytest.mark.asyncio
async def test_me_carries_the_default_banner_size(client, db_session):
    user, _ = await make_portal_user(db_session, username="hc-default", display_name="Alice")
    client.cookies.set(PORTAL_COOKIE, portal_token(user.username))
    r = await client.get(_ME)
    assert r.status_code == 200, r.text
    assert r.json()["ui"]["hero_trend_count"] == _DEFAULT


@pytest.mark.asyncio
async def test_me_follows_the_admin_setting(client, db_session):
    await update_portal_settings(db_session, {HERO_TREND_COUNT_SETTING: 15})
    user, _ = await make_portal_user(db_session, username="hc-set", display_name="Alice")
    client.cookies.set(PORTAL_COOKIE, portal_token(user.username))
    r = await client.get(_ME)
    assert r.json()["ui"]["hero_trend_count"] == 15


@pytest.mark.asyncio
async def test_me_says_zero_when_the_banner_is_turned_off(client, db_session):
    """The one value the home must not guess: zero means hold no place."""
    await update_portal_settings(db_session, {HERO_TREND_COUNT_SETTING: 0})
    user, _ = await make_portal_user(db_session, username="hc-off", display_name="Alice")
    client.cookies.set(PORTAL_COOKIE, portal_token(user.username))
    r = await client.get(_ME)
    assert r.json()["ui"]["hero_trend_count"] == 0


@pytest.mark.asyncio
async def test_signing_in_carries_the_banner_size_too(db_session):
    """Signing in lands on the home without a /auth/me round-trip."""
    await update_portal_settings(db_session, {HERO_TREND_COUNT_SETTING: 7})
    _user, profile = await make_portal_user(db_session, username="hc-login", display_name="Alice")
    flags = await _serialize_portal_ui_flags(db_session, profile)
    assert flags["hero_trend_count"] == 7


@pytest.mark.asyncio
async def test_both_degraded_paths_still_carry_the_field(db_session):
    """A settings read that fails must not drop the field from the payload."""
    _user, profile = await make_portal_user(db_session, username="hc-down", display_name="Alice")
    boom = AsyncMock(side_effect=RuntimeError("settings unavailable"))

    with patch("api.auth._portal.get_portal_flag", new=boom):
        login_flags = await _safe_serialize_portal_ui_flags(db_session, profile)
    with patch("api.portal.auth.get_portal_flag", new=boom):
        me_flags = await _safe_serialize_ui_flags(db_session, profile)

    assert login_flags["hero_trend_count"] == _DEFAULT
    assert me_flags["hero_trend_count"] == _DEFAULT


@pytest.mark.asyncio
async def test_every_ui_payload_agrees_on_its_keys(db_session):
    """Sign-in serves a subset of /auth/me: whatever it serves must match."""
    _user, profile = await make_portal_user(db_session, username="hc-shape", display_name="Alice")
    login_flags = await _serialize_portal_ui_flags(db_session, profile)
    me_flags = await _safe_serialize_ui_flags(db_session, profile)
    assert set(login_flags) <= set(me_flags)
    for key in login_flags:
        assert login_flags[key] == me_flags[key], key

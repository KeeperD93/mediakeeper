"""Names that pass for the team: no member may pick one as a whole username, look-alikes
included, and who has one already keeps it."""
from __future__ import annotations

import pytest

from tests._portal_profile_helpers import PORTAL_COOKIE, make_portal_user, portal_token

CHECK_URL = "/api/portal/profiles/me/check-username"
STATE_URL = "/api/portal/profiles/me/username-state"
ME_URL = "/api/portal/profiles/me"


async def _login(client, db_session, **kwargs):
    user, profile = await make_portal_user(db_session, **kwargs)
    client.cookies.set(PORTAL_COOKIE, portal_token(user.username))
    return user, profile


async def _verdict(client, name: str) -> str:
    return (await client.get(CHECK_URL, params={"name": name})).json()["reason"]


@pytest.mark.asyncio
@pytest.mark.parametrize("name", [
    "MediaKeeper", "media keeper", "Mod\u00e9rateur", "MODERATEUR", "Mod\u00e9ratrice", "moderatrice",
    "Moderator", "Support", "Staff",
    "S-t-a-f-f", "St@ff", "Supp\u25cbrt", "".join(map(chr, (0xA4E2, 0xA4D4, 0xA4EE, 0xA4DD, 0xA4DD))),
])
async def test_a_member_cannot_pick_a_team_name(client, db_session, name):
    await _login(client, db_session, username="carol", display_name="Carol")
    assert await _verdict(client, name) == "reserved"
    resp = await client.put(ME_URL, json={"display_name": name})
    assert (resp.status_code, resp.json()["detail"]) == (409, "display_name_reserved")


@pytest.mark.asyncio
@pytest.mark.parametrize("name", [
    "Staffy", "Support Lyon", "MediaKeeper Fan", "Moderato", "Support2",
    "Support \uc11c\uc6b8", "Staff \u6771\u4eac",  # Seoul, Tokyo
])
async def test_a_team_word_inside_a_longer_name_is_free(client, db_session, name):
    await _login(client, db_session, username="carol", display_name="Carol")
    assert await _verdict(client, name) == "free"


@pytest.mark.asyncio
async def test_a_member_keeps_the_team_name_they_already_have(client, db_session):
    await _login(client, db_session, username="dave", display_name="Support", changed_days_ago=30)
    assert await _verdict(client, "Support") == "current"
    assert (await client.get(STATE_URL)).json()["locked"] is True


@pytest.mark.asyncio
async def test_an_admin_may_wear_a_team_name(client, db_session):
    await _login(client, db_session, username="olivia", display_name="Olivia", role="admin")
    assert await _verdict(client, "MediaKeeper") == "free"

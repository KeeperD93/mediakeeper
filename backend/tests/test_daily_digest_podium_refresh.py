"""Every cached digest goes when a member's podium row changes outside their own
profile save: an admin rename, a name reset, a role, a forced-public profile, an avatar;
and when a save only tells the others the name they may read."""
from __future__ import annotations

import pytest

from api.auth import ensure_portal_admin_profile
from models.portal.xp_ledger import XpLedger
from services.portal import admin_users, admin_users_actions, admin_users_security
from services.portal import daily_digest as dd_svc
from services.portal._pseudo_words import generate_pseudo
from tests._portal_profile_helpers import PORTAL_COOKIE, make_portal_user, portal_token


@pytest.fixture
def cleared(monkeypatch) -> list[bool]:
    calls: list[bool] = []
    monkeypatch.setattr(dd_svc, "clear_cache", lambda: calls.append(True))
    return calls


@pytest.mark.asyncio
async def test_an_admin_rename_rebuilds_every_digest(db_session, cleared):
    user, profile = await make_portal_user(db_session, username="alice", display_name="Alice")
    await admin_users.update_user_identity(db_session, profile, user, first_name="Alice")
    assert cleared == []  # the name did not change

    await admin_users.update_user_identity(db_session, profile, user, display_name="Alicia")
    assert cleared == [True]


@pytest.mark.asyncio
async def test_a_name_reset_rebuilds_every_digest(db_session, admin_user, cleared):
    _, profile = await make_portal_user(db_session, username="alice", display_name="Alice")
    await admin_users_security.reset_display_name(db_session, profile, admin_user_id=admin_user.id)
    assert cleared == [True]


@pytest.mark.asyncio
async def test_a_forced_public_profile_rebuilds_every_digest(client, db_session, cleared):
    user, _ = await make_portal_user(db_session, username="alice", display_name="Alice", is_public=False)
    admin, _ = await make_portal_user(db_session, username="olivia", display_name="Olivia", role="admin")
    client.cookies.set(PORTAL_COOKIE, portal_token(admin.username))
    resp = await client.put(f"/api/portal/admin/users/{user.id}/force-public", params={"forced": True})
    assert resp.status_code == 200, resp.text
    assert cleared == [True]


@pytest.mark.asyncio
async def test_removing_an_avatar_rebuilds_every_digest(client, db_session, cleared):
    user, _ = await make_portal_user(db_session, username="alice", display_name="Alice")
    client.cookies.set(PORTAL_COOKIE, portal_token(user.username))
    assert (await client.delete("/api/portal/profiles/me/avatar")).status_code == 200
    assert cleared == [True]


async def _first_of_the_podium(client, viewer) -> str:
    client.cookies.set(PORTAL_COOKIE, portal_token(viewer.username))
    digest = (await client.get("/api/portal/daily-digest")).json()["digest"]
    return digest["ranking"]["top3"][0]["display_name"]


async def test_the_podium_follows_a_name_kept_then_taken_back_with_the_role(client, db_session):
    """The stored name never changes here: only the flag tells whether the others read it."""
    olivia, profile = await make_portal_user(db_session, username="olivia", role="admin", must_set=True)
    bob, _ = await make_portal_user(db_session, username="bob", display_name="Bob")
    db_session.add(XpLedger(user_id=olivia.id, action="watch_movie", reference="12345", xp=100))
    await db_session.commit()
    provisional = generate_pseudo(olivia.id, "fr")
    assert await _first_of_the_podium(client, bob) == provisional

    client.cookies.set(PORTAL_COOKIE, portal_token(olivia.username))
    kept = await client.put("/api/portal/profiles/me", json={"display_name": "olivia"})
    assert kept.status_code == 200, kept.text
    assert await _first_of_the_podium(client, bob) == "olivia"

    await db_session.refresh(profile)
    await admin_users_actions.update_role(db_session, profile, role="viewer", admin_user_id=None)
    assert await _first_of_the_podium(client, bob) == provisional


async def test_a_role_given_again_rebuilds_nothing(db_session, cleared):
    _, profile = await make_portal_user(db_session, username="alice", display_name="Alice")
    await admin_users_actions.update_role(db_session, profile, role="viewer", admin_user_id=None)
    assert cleared == []
    await admin_users_actions.update_role(db_session, profile, role="moderator", admin_user_id=None)
    assert cleared == [True]


async def test_the_role_a_sign_in_gives_back_rebuilds_every_digest_once(db_session, cleared):
    """Their own digest would keep them without the administrator icon for an hour."""
    olivia, _ = await make_portal_user(db_session, username="olivia", display_name="Olivia")
    await ensure_portal_admin_profile(olivia, db_session)
    assert cleared == [True]
    await ensure_portal_admin_profile(olivia, db_session)
    assert cleared == [True]

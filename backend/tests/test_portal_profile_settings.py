"""Username lock + auto-resolve + check-username endpoint coverage.

Avatar upload and public profile lookup live in
``test_portal_avatar_upload.py`` and ``test_portal_public_profile.py``.
"""
from __future__ import annotations

import pytest

from models.portal.account_sign_in import AccountSignIn
from services.portal.display_name_rules import is_display_name_locked
from services.portal.profiles import (
    DISPLAY_NAME_LOCK_DAYS,
    resolve_unique_display_name,
)
from tests._portal_profile_helpers import (
    PORTAL_COOKIE, make_portal_user, portal_token,
)


# ─────────────────────────────────────────────────────────────────────────
# Service layer
# ─────────────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_resolve_unique_display_name_appends_suffix(db_session):
    await make_portal_user(db_session, username="alice", display_name="alice")
    await make_portal_user(db_session, username="bob", display_name="alice2")
    assert await resolve_unique_display_name(db_session, "alice") == "alice3"


@pytest.mark.asyncio
async def test_resolve_unique_display_name_case_insensitive(db_session):
    await make_portal_user(db_session, username="alice", display_name="Alice")
    assert await resolve_unique_display_name(db_session, "ALICE") == "ALICE2"


@pytest.mark.asyncio
async def test_resolve_unique_excludes_current_user(db_session):
    user, _ = await make_portal_user(db_session, username="alice", display_name="Alice")
    resolved = await resolve_unique_display_name(
        db_session, "alice", exclude_user_id=user.id,
    )
    assert resolved == "alice"


@pytest.mark.asyncio
async def test_is_display_name_locked_inside_window(db_session):
    _, profile = await make_portal_user(
        db_session, username="alice", changed_days_ago=10,
    )
    assert is_display_name_locked(profile) is True


@pytest.mark.asyncio
async def test_is_display_name_locked_after_window(db_session):
    _, profile = await make_portal_user(
        db_session, username="alice", changed_days_ago=DISPLAY_NAME_LOCK_DAYS + 1,
    )
    assert is_display_name_locked(profile) is False


@pytest.mark.asyncio
async def test_is_display_name_locked_when_must_set(db_session):
    _, profile = await make_portal_user(
        db_session, username="alice", must_set=True, changed_days_ago=1,
    )
    assert is_display_name_locked(profile) is False


# ─────────────────────────────────────────────────────────────────────────
# PUT /me — first set, lock, auto-resolve
# ─────────────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_put_me_first_set_clears_must_set(client, db_session):
    user, _ = await make_portal_user(
        db_session, username="alice", display_name="alice", must_set=True,
    )
    client.cookies.set(PORTAL_COOKIE, portal_token(user.username))

    resp = await client.put("/api/portal/profiles/me", json={"display_name": "Cinephile42"})
    assert resp.status_code == 200, resp.text

    body = resp.json()
    assert body["display_name"] == "Cinephile42"
    assert body["display_name_must_set"] is False
    assert body["display_name_changed_at"] is not None


@pytest.mark.asyncio
async def test_the_name_to_sign_in_with_is_shown_to_its_owner_only(client, db_session):
    alice, _ = await make_portal_user(db_session, username="alice.emby", display_name="Captain", must_set=False)
    bob, _ = await make_portal_user(db_session, username="bob", display_name="Bob", must_set=False)

    client.cookies.set(PORTAL_COOKIE, portal_token(alice.username))
    mine = (await client.get("/api/portal/auth/me")).json()["profile"]
    client.cookies.set(PORTAL_COOKIE, portal_token(bob.username))
    seen = await client.get(f"/api/portal/profiles/{alice.id}")

    assert mine["username"] == "alice.emby"
    assert seen.status_code == 200
    assert "alice.emby" not in seen.text


@pytest.mark.asyncio
async def test_put_me_rejects_change_within_lock(client, db_session):
    user, _ = await make_portal_user(
        db_session, username="alice", display_name="Alice", changed_days_ago=10,
    )
    client.cookies.set(PORTAL_COOKIE, portal_token(user.username))

    resp = await client.put("/api/portal/profiles/me", json={"display_name": "Alice2"})
    assert resp.status_code == 403
    assert resp.json()["detail"] == "display_name_locked"


@pytest.mark.asyncio
async def test_put_me_rejects_collision_with_409(client, db_session):
    await make_portal_user(db_session, username="bob", display_name="Taken")
    user, _ = await make_portal_user(
        db_session, username="alice", display_name="alice", must_set=True,
    )
    client.cookies.set(PORTAL_COOKIE, portal_token(user.username))

    resp = await client.put("/api/portal/profiles/me", json={"display_name": "taken"})
    assert resp.status_code == 409
    assert resp.json()["detail"] == "display_name_taken"


@pytest.mark.asyncio
async def test_put_me_same_display_name_does_not_relock(client, db_session):
    user, _ = await make_portal_user(
        db_session, username="alice", display_name="Alice",
        changed_days_ago=DISPLAY_NAME_LOCK_DAYS + 5,
    )
    client.cookies.set(PORTAL_COOKIE, portal_token(user.username))

    resp = await client.put("/api/portal/profiles/me", json={"bio": "hello"})
    assert resp.status_code == 200
    assert resp.json()["bio"] == "hello"


# ─────────────────────────────────────────────────────────────────────────
# /me/check-username
# ─────────────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_check_username_free(client, db_session):
    user, _ = await make_portal_user(
        db_session, username="alice", display_name="Alice", must_set=True,
    )
    client.cookies.set(PORTAL_COOKIE, portal_token(user.username))

    resp = await client.get(
        "/api/portal/profiles/me/check-username", params={"name": "Brand_New"},
    )
    body = resp.json()
    assert resp.status_code == 200
    assert body["available"] is True
    assert body["reason"] == "free"


@pytest.mark.asyncio
async def test_check_username_taken_case_insensitive(client, db_session):
    await make_portal_user(db_session, username="bob", display_name="Cinephile")
    user, _ = await make_portal_user(
        db_session, username="alice", display_name="Alice", must_set=True,
    )
    client.cookies.set(PORTAL_COOKIE, portal_token(user.username))

    resp = await client.get(
        "/api/portal/profiles/me/check-username", params={"name": "cinephile"},
    )
    body = resp.json()
    assert body["available"] is False
    assert body["reason"] == "taken"
    assert body["suggestions"], "should suggest free variants"
    assert all(s.lower().startswith("cinephile") for s in body["suggestions"])
    assert "cinephile2" in [s.lower() for s in body["suggestions"]]


@pytest.mark.asyncio
async def test_check_username_locked(client, db_session):
    user, _ = await make_portal_user(
        db_session, username="alice", display_name="Alice", changed_days_ago=10,
    )
    client.cookies.set(PORTAL_COOKIE, portal_token(user.username))

    resp = await client.get(
        "/api/portal/profiles/me/check-username", params={"name": "NewName"},
    )
    body = resp.json()
    assert body["available"] is False
    assert body["reason"] == "locked"
    assert body["locked_until"] is not None


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["admin", "Admin", "ADMIN", "administrateur", "ROOT"])
async def test_check_username_reserved(client, db_session, name):
    user, _ = await make_portal_user(
        db_session, username="alice", display_name="Alice", must_set=True,
    )
    client.cookies.set(PORTAL_COOKIE, portal_token(user.username))
    resp = await client.get(
        "/api/portal/profiles/me/check-username", params={"name": name},
    )
    body = resp.json()
    assert body["available"] is False
    assert body["reason"] == "reserved"


async def _checked(client, name: str) -> dict:
    return (await client.get("/api/portal/profiles/me/check-username", params={"name": name})).json()


@pytest.mark.asyncio
@pytest.mark.parametrize(("name", "told"), [
    ("alice", True), ("ALICE", True), (" Alic\u00e9 ", True), ("Al1ce", True), ("Bella", False),
])
async def test_a_member_is_told_that_a_name_is_their_sign_in_name_and_may_take_it(client, db_session, name, told):
    user, _ = await make_portal_user(db_session, username="alice", display_name="Renard-Bleu-42", must_set=True)
    client.cookies.set(PORTAL_COOKIE, portal_token(user.username))

    checked = await _checked(client, name)

    assert (checked["available"], checked["exposes_sign_in_name"]) == (True, told)
    assert (await client.put("/api/portal/profiles/me", json={"display_name": name})).status_code == 200


@pytest.mark.asyncio
async def test_a_member_renamed_on_the_media_server_is_told_of_the_name_they_type_there(client, db_session):
    """The account keeps the name it was created with: only its sign-ins know the new one."""
    alice, _ = await make_portal_user(db_session, username="alice", display_name="Nora-Lune")
    db_session.add(AccountSignIn(user_id=alice.id, name="nora-lune", device="Firefox"))
    await db_session.commit()
    client.cookies.set(PORTAL_COOKIE, portal_token(alice.username))

    assert (await _checked(client, "NORA-LUNE"))["exposes_sign_in_name"] is True
    assert (await _checked(client, "Bella"))["exposes_sign_in_name"] is False
    me = (await client.get("/api/portal/auth/me")).json()["profile"]
    assert me["display_name_is_sign_in_name"] is True


@pytest.mark.asyncio
async def test_a_sign_in_name_already_worn_is_still_told_and_a_refused_one_is_not(client, db_session):
    alice, _ = await make_portal_user(db_session, username="alice", display_name="Alice")
    bob, _ = await make_portal_user(db_session, username="bob", display_name="Bella")
    await make_portal_user(db_session, username="carol", display_name="Bob")

    client.cookies.set(PORTAL_COOKIE, portal_token(alice.username))
    worn = await _checked(client, "Alice")
    client.cookies.set(PORTAL_COOKIE, portal_token(bob.username))
    refused = await _checked(client, "bob")

    assert (worn["reason"], worn["exposes_sign_in_name"]) == ("current", True)
    assert (refused["reason"], refused["exposes_sign_in_name"]) == ("taken", False)


@pytest.mark.asyncio
async def test_nothing_tells_the_sign_in_name_of_someone_else(client, db_session):
    """Same answer for a name that signs somebody in and for one that signs nobody in."""
    olivia, _ = await make_portal_user(db_session, username="olivia", display_name="Renard-Bleu-42", must_set=True)
    db_session.add(AccountSignIn(user_id=olivia.id, name="nora-lune", device="Firefox"))
    await make_portal_user(db_session, username="oscar", display_name="Bella", role="admin")
    alice, _ = await make_portal_user(db_session, username="alice", display_name="Alice", must_set=True)
    client.cookies.set(PORTAL_COOKIE, portal_token(alice.username))

    nobody = await _checked(client, "Nobody")

    assert (nobody["reason"], nobody["exposes_sign_in_name"]) == ("free", False)
    for name in ("olivia", "nora-lune", "oscar"):
        assert await _checked(client, name) == nobody


@pytest.mark.asyncio
async def test_put_me_rejects_reserved_name(client, db_session):
    user, _ = await make_portal_user(
        db_session, username="alice", display_name="Alice", must_set=True,
    )
    client.cookies.set(PORTAL_COOKIE, portal_token(user.username))
    resp = await client.put("/api/portal/profiles/me", json={"display_name": "root"})
    assert resp.status_code == 409
    assert resp.json()["detail"] == "display_name_reserved"


@pytest.mark.asyncio
async def test_put_me_rejects_unknown_field(client, db_session):
    # ProfileUpdate uses extra="forbid": an unknown key is a 422, not silently dropped.
    user, _ = await make_portal_user(db_session, username="ulrich", display_name="Ulrich")
    client.cookies.set(PORTAL_COOKIE, portal_token(user.username))
    resp = await client.put("/api/portal/profiles/me", json={"bogus_field": "x"})
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_admin_can_keep_admin_username(client, db_session):
    admin, _ = await make_portal_user(
        db_session, username="admin", display_name="admin", role="admin",
    )
    client.cookies.set(PORTAL_COOKIE, portal_token(admin.username))
    resp = await client.put("/api/portal/profiles/me", json={"bio": "hi"})
    assert resp.status_code == 200
    assert resp.json()["bio"] == "hi"


@pytest.mark.asyncio
async def test_admin_is_told_of_a_name_still_owed(client, db_session):
    admin, _ = await make_portal_user(
        db_session, username="admin", display_name="admin", role="admin",
        must_set=True,
    )
    client.cookies.set(PORTAL_COOKIE, portal_token(admin.username))
    resp = await client.get("/api/portal/profiles/me")
    body = resp.json()
    assert body["display_name_must_set"] is True


@pytest.mark.asyncio
async def test_check_username_current_returns_available(client, db_session):
    user, _ = await make_portal_user(
        db_session, username="alice", display_name="Alice", changed_days_ago=10,
    )
    client.cookies.set(PORTAL_COOKIE, portal_token(user.username))

    resp = await client.get(
        "/api/portal/profiles/me/check-username", params={"name": "alice"},
    )
    body = resp.json()
    assert body["available"] is True
    assert body["reason"] == "current"

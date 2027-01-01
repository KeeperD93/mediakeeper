"""Users page, "Create an administrator": the local account it makes is for a
name declared in MK_ADMIN_USERS, can sign in, and must change its password
before anything else. Synthetic users only."""
from __future__ import annotations

import unicodedata

import pytest
from sqlalchemy import func, select

from constants.security import ACCOUNT_DISABLED
from models.portal.audit import AdminAuditLog
from models.portal.profile import UserProfile
from models.user import User
from tests._session_tokens import session_token

NEW_ADMIN = "second-admin"
PASSWORD = "Test-Pass-12345"
NEW_PASSWORD = "Fresh-Pass-67890!"
URL = "/api/portal/admin/users/local"


@pytest.fixture(autouse=True)
def emby_users(monkeypatch):
    """The Emby users the creation compares names with: none unless a test adds some."""
    users: list[dict] = []

    async def _list(_db):
        return users

    monkeypatch.setattr("services.portal.admin_users_emby.list_emby_users", _list)
    return users


async def _create(client, admin_user, username: str, **fields) -> dict:
    client.cookies.set(
        "mk_token", session_token(admin_user.username, "admin"),
    )
    resp = await client.post(URL, json={"username": username, "password": PASSWORD, **fields})
    assert resp.status_code == 200, resp.text
    return resp.json()


async def _accounts_named(db_session, username: str) -> int:
    return (await db_session.execute(
        select(func.count()).select_from(User).where(User.username == username)
    )).scalar_one()


async def _created(db_session, body: dict) -> tuple[User, UserProfile]:
    user = (await db_session.execute(select(User).where(User.id == body["user_id"]))).scalar_one()
    profile = (await db_session.execute(
        select(UserProfile).where(UserProfile.id == body["profile_id"])
    )).scalar_one()
    return user, profile


@pytest.mark.asyncio
async def test_created_admin_signs_in_and_must_change_password(
    client, admin_user, db_session, monkeypatch,
):
    monkeypatch.setenv("MK_ADMIN_USERS", f"admin,{NEW_ADMIN}")
    body = await _create(client, admin_user, NEW_ADMIN)
    assert body["ok"] is True

    user, profile = await _created(db_session, body)
    assert user.is_active is True
    assert user.must_change_password is True
    assert (profile.role, profile.source, profile.emby_user_id) == ("admin", "local", None)
    audit = (await db_session.execute(
        select(AdminAuditLog).where(AdminAuditLog.target_user_id == user.id)
    )).scalar_one()
    assert audit.payload["role"] == "admin"

    resp = await client.post(
        "/api/auth/portal-login", json={"username": NEW_ADMIN, "password": PASSWORD},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["scope"] == "admin"
    assert resp.json()["must_change_password"] is True


@pytest.mark.asyncio
async def test_refuses_a_name_not_declared_admin(client, admin_user, db_session, monkeypatch):
    monkeypatch.setenv("MK_ADMIN_USERS", "admin")
    assert await _create(client, admin_user, NEW_ADMIN) == {"error": "not_admin_name"}
    assert await _accounts_named(db_session, NEW_ADMIN) == 0


@pytest.mark.asyncio
async def test_name_must_be_spelled_as_declared(client, admin_user, db_session, monkeypatch):
    """Sign-in compares the account name with the list exactly: creation does too."""
    monkeypatch.setenv("MK_ADMIN_USERS", "admin,Second-Admin")
    assert await _create(client, admin_user, NEW_ADMIN) == {"error": "not_admin_name"}

    body = await _create(client, admin_user, "  Second-Admin  ")
    user, _ = await _created(db_session, body)
    assert user.username == "Second-Admin"


@pytest.mark.asyncio
async def test_refuses_a_name_pasted_in_pieces(client, admin_user, db_session, monkeypatch):
    """An accent apart from its letter: it never equals the same name typed."""
    in_pieces = unicodedata.normalize("NFD", "élodie")
    monkeypatch.setenv("MK_ADMIN_USERS", f"admin,{in_pieces}")
    assert await _create(client, admin_user, in_pieces) == {"error": "username_unmatchable"}
    assert await _accounts_named(db_session, in_pieces) == 0


@pytest.mark.asyncio
@pytest.mark.parametrize(("username", "typed"), [("Élodie", "élodie"), ("Дмитрий", "дмитрий"), ("Élodie", "ÉLODIE")])
async def test_a_capital_outside_a_to_z_is_a_capital_as_any_other(client, admin_user, monkeypatch, username, typed):
    """The database only knows those from A to Z in production: nothing asks it here."""
    monkeypatch.setenv("MK_ADMIN_USERS", f"admin,{username}")
    assert (await _create(client, admin_user, username))["ok"] is True
    for name in (username, typed):
        resp = await client.post("/api/auth/login", json={"username": name, "password": PASSWORD})
        assert resp.status_code == 200, resp.text


@pytest.mark.asyncio
async def test_a_lowercase_accented_name_signs_in_typed_with_a_capital(
    client, admin_user, monkeypatch,
):
    monkeypatch.setenv("MK_ADMIN_USERS", "admin,élodie")
    assert (await _create(client, admin_user, "élodie"))["ok"] is True
    resp = await client.post("/api/auth/login", json={"username": "Élodie", "password": PASSWORD})
    assert resp.status_code == 200, resp.text
    assert resp.json()["must_change_password"] is True


@pytest.mark.asyncio
@pytest.mark.parametrize("held", ["Élodie", unicodedata.normalize("NFD", "élodie")], ids=["capital", "decomposed"])
async def test_refuses_a_name_already_taken_but_for_its_accent(client, admin_user, db_session, monkeypatch, held):
    db_session.add(User(username=held, hashed_password="x", is_active=True))
    await db_session.commit()
    monkeypatch.setenv("MK_ADMIN_USERS", "admin,élodie")
    assert await _create(client, admin_user, "élodie") == {"error": "username_taken"}
    assert await _accounts_named(db_session, "élodie") == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("older_twins", [[], ["ADMIN"]], ids=["by one account", "by two accounts"])
async def test_refuses_a_name_already_taken_in_another_case(
    client, admin_user, db_session, monkeypatch, older_twins,
):
    db_session.add_all(User(username=name, hashed_password="x", is_active=True) for name in older_twins)
    await db_session.commit()
    monkeypatch.setenv("MK_ADMIN_USERS", "admin,Admin")
    assert await _create(client, admin_user, "Admin") == {"error": "username_taken"}
    assert await _accounts_named(db_session, "Admin") == 0


@pytest.mark.asyncio
@pytest.mark.parametrize(("username", "emby_name"), [
    (NEW_ADMIN, "Second-Admin"),
    (NEW_ADMIN, "  SECOND-ADMIN  "),
    (NEW_ADMIN, "\u017fecond-admin"),  # "ſ" meets "s" through capitals only
    ("kris", "\u212ari\u017f"),  # Kelvin sign through small letters, "ſ" through capitals
    ("\u00e9lodie", "E\u0301lodie"),  # the accent typed apart from its letter
])
async def test_refuses_an_emby_namesake(
    client, admin_user, db_session, monkeypatch, emby_users, username, emby_name,
):
    """The Emby sign-in finds an account by name: an Emby user of the same name
    would enter the admin account with their Emby password."""
    monkeypatch.setenv("MK_ADMIN_USERS", f"admin,{username}")
    emby_users.append({"Name": emby_name, "Id": "emby-1"})
    assert await _create(client, admin_user, username) == {"error": "username_on_emby"}
    assert await _accounts_named(db_session, username) == 0


@pytest.mark.asyncio
async def test_portal_stays_closed_until_the_temporary_password_is_changed(
    client, admin_user, monkeypatch,
):
    """Signed in with the password the creating admin chose, the new admin may
    only change it: the portal, admin pages included, opens afterwards."""
    monkeypatch.setenv("MK_ADMIN_USERS", f"admin,{NEW_ADMIN}")
    await _create(client, admin_user, NEW_ADMIN)
    resp = await client.post(
        "/api/auth/portal-login", json={"username": NEW_ADMIN, "password": PASSWORD},
    )
    assert resp.status_code == 200, resp.text

    for resp in (
        await client.get("/api/portal/auth/me"),
        await client.get("/api/portal/admin/stats"),
        await client.patch("/api/portal/admin/maintenance", json={"enabled": True}),
        await client.post("/api/portal/admin/requests/enter"),
    ):
        assert (resp.status_code, resp.json()["detail"]) == (403, "must_change_password")

    resp = await client.post("/api/auth/change-password", json={
        "current_password": PASSWORD,
        "new_password": NEW_PASSWORD,
        "confirm_password": NEW_PASSWORD,
    })
    assert resp.status_code == 200, resp.text
    assert (await client.post("/api/portal/admin/requests/enter")).status_code == 200
    assert (await client.get("/api/portal/admin/stats")).status_code == 200


@pytest.mark.asyncio
async def test_unticked_active_box_keeps_the_account_off(client, admin_user, db_session, monkeypatch):
    monkeypatch.setenv("MK_ADMIN_USERS", f"admin,{NEW_ADMIN}")
    body = await _create(client, admin_user, NEW_ADMIN, account_active=False)
    user, profile = await _created(db_session, body)
    assert user.is_active is False
    assert profile.account_active is False

    resp = await client.post("/api/auth/login", json={"username": NEW_ADMIN, "password": PASSWORD})
    assert resp.status_code == 403
    assert resp.json()["detail"] == ACCOUNT_DISABLED


@pytest.mark.asyncio
async def test_role_is_not_accepted(client, admin_user, db_session, monkeypatch):
    """The screen only creates administrators: a role sent along is refused."""
    monkeypatch.setenv("MK_ADMIN_USERS", f"admin,{NEW_ADMIN}")
    client.cookies.set(
        "mk_token", session_token(admin_user.username, "admin"),
    )
    resp = await client.post(
        URL, json={"username": NEW_ADMIN, "password": PASSWORD, "role": "viewer"},
    )
    assert resp.status_code == 422
    assert await _accounts_named(db_session, NEW_ADMIN) == 0

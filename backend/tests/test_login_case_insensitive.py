"""Case-insensitive lookup on /api/auth/login.

The canonical ``users.username`` row is preserved in the DB; only the
lookup is normalised so users can type their handle in any letter case.
The response keeps echoing the canonical form so downstream clients see
exactly what's stored.
"""
from __future__ import annotations

from unittest.mock import AsyncMock, patch

import httpx
import pytest
from sqlalchemy import event

from core.security import EXTERNAL_AUTH_PASSWORD_SENTINEL, hash_password, is_backoffice_admin
from models.portal.profile import UserProfile
from models.user import User
from services.account_lookup import account_named
from tests._signin_media_server_helpers import media_server


async def _create_mixed_case_admin(db_session) -> User:
    user = User(
        username="AdminUser",
        hashed_password=hash_password("TestPassword123!"),
        is_active=True,
        must_change_password=False,
    )
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)
    return user


@pytest.mark.asyncio
async def test_admin_login_lowercase_input_matches_mixed_case_user(
    client, db_session, monkeypatch,
):
    monkeypatch.setenv("MK_ADMIN_USERS", "AdminUser")
    await _create_mixed_case_admin(db_session)

    resp = await client.post(
        "/api/auth/login",
        json={"username": "adminuser", "password": "TestPassword123!"},
    )
    assert resp.status_code == 200
    assert resp.json()["success"] is True


@pytest.mark.asyncio
async def test_admin_login_uppercase_input_matches_mixed_case_user(
    client, db_session, monkeypatch,
):
    monkeypatch.setenv("MK_ADMIN_USERS", "AdminUser")
    await _create_mixed_case_admin(db_session)

    resp = await client.post(
        "/api/auth/login",
        json={"username": "ADMINUSER", "password": "TestPassword123!"},
    )
    assert resp.status_code == 200
    assert resp.json()["success"] is True


@pytest.mark.asyncio
async def test_login_response_returns_canonical_username(
    client, db_session, monkeypatch,
):
    monkeypatch.setenv("MK_ADMIN_USERS", "AdminUser")
    await _create_mixed_case_admin(db_session)

    resp = await client.post(
        "/api/auth/login",
        json={"username": "adminuser", "password": "TestPassword123!"},
    )
    assert resp.status_code == 200
    assert resp.json()["username"] == "AdminUser"


@pytest.mark.asyncio
async def test_portal_login_admin_case_insensitive_routes_to_admin(
    client, db_session, monkeypatch,
):
    """Typing the admin username in any case must still hit the admin
    scope on /portal-login, not cascade to the Emby fallback."""
    monkeypatch.setenv("MK_ADMIN_USERS", "AdminUser")
    await _create_mixed_case_admin(db_session)

    resp = await client.post(
        "/api/auth/portal-login",
        json={"username": "adminuser", "password": "TestPassword123!"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["success"] is True
    assert body["scope"] == "admin"
    assert body["username"] == "AdminUser"


@pytest.mark.asyncio
@pytest.mark.parametrize("route", ["login", "portal-login"])
@pytest.mark.parametrize(("typed", "opens"), [("boss", "boss"), (" BOSS ", "BOSS"), ("Boss", None)])
async def test_two_accounts_a_capital_apart_are_told_by_the_spelling_typed(
    client, db_session, monkeypatch, route, typed, opens,
):
    """Refused like an unknown name in any other: the page used to fail for both."""
    monkeypatch.setenv("MK_ADMIN_USERS", "boss,BOSS")
    db_session.add_all(
        User(username=name, hashed_password=hash_password("TestPassword123!"), is_active=True, must_change_password=False)
        for name in ("boss", "BOSS")
    )
    await db_session.commit()

    with media_server(httpx.Response(401)):
        resp = await client.post(f"/api/auth/{route}", json={"username": typed, "password": "TestPassword123!"})

    assert (resp.status_code, resp.json().get("username")) == ((200, opens) if opens else (401, None))
    assert resp.json().get("detail") == (None if opens else "invalid_credentials")


@pytest.mark.asyncio
@pytest.mark.parametrize("route", ["login", "portal-login"])
@pytest.mark.parametrize("typed", ["\u00c9lodie", "\u00e9lodie", "e\u0301LODIE"], ids=["as it is", "in small letters", "decomposed"])
async def test_a_name_with_an_accented_capital_signs_in(client, db_session, monkeypatch, route, typed):
    """The database of production leaves that capital as it is."""
    monkeypatch.setenv("MK_ADMIN_USERS", "\u00c9lodie")
    db_session.add(User(
        username="\u00c9lodie", hashed_password=hash_password("TestPassword123!"), is_active=True, must_change_password=False,
    ))
    await db_session.commit()

    with media_server(httpx.Response(401)):
        resp = await client.post(f"/api/auth/{route}", json={"username": typed, "password": "TestPassword123!"})

    assert (resp.status_code, resp.json().get("username")) == (200, "\u00c9lodie")


@pytest.mark.asyncio
async def test_two_accounts_an_accented_capital_apart_are_never_a_guess(db_session):
    names = ("\u00c9lodie", "\u00e9lodie")
    db_session.add_all(User(username=name, hashed_password="x", is_active=True) for name in names)
    await db_session.commit()

    found = {typed: await account_named(db_session, typed) for typed in (*names, "\u00c9LODIE", "elodie")}

    assert {typed: user and user.username for typed, user in found.items()} == {
        "\u00c9lodie": "\u00c9lodie", "\u00e9lodie": "\u00e9lodie", "\u00c9LODIE": None, "elodie": None,
    }


@pytest.mark.asyncio
async def test_a_name_nobody_bears_is_looked_up_like_any_other(db_session):
    """One query fewer would tell, by the time it takes, which names have an account."""
    db_session.add(User(username="alice", hashed_password="x", is_active=True))
    await db_session.commit()
    asked, engine = [], db_session.bind.sync_engine

    def note(_conn, _cursor, statement, *_):
        asked.append(statement.partition("WHERE")[0])

    event.listen(engine, "before_cursor_execute", note)
    try:
        assert await account_named(db_session, "Alice") is not None
        known, asked[:] = list(asked), []
        assert await account_named(db_session, "nobody") is None
    finally:
        event.remove(engine, "before_cursor_execute", note)

    assert asked == known


@pytest.mark.asyncio
async def test_emby_auth_lookup_is_case_insensitive(db_session):
    """The Emby cascade (services.portal.emby_auth.authenticate_emby_user)
    must match an imported user regardless of the casing the visitor types.

    Without this, ``/portal-login`` rejects a valid Emby user with
    ``401 invalid_credentials`` whenever the typed casing differs from
    the canonical one stored in the DB — which is exactly what
    motivated this complementary fix to Cycle 1.
    """
    # Imported Emby user — sentinel password, canonical mixed case.
    user = User(
        username="Alice",
        hashed_password=hash_password(EXTERNAL_AUTH_PASSWORD_SENTINEL),
        is_active=True,
        must_change_password=False,
    )
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)

    profile = UserProfile(
        user_id=user.id,
        display_name="Alice",
        role="viewer",
        account_active=True,
    )
    db_session.add(profile)
    await db_session.commit()

    # Mock the Emby HTTP client + the active media source so the function
    # never reaches a real Emby instance during the test.
    fake_emby_response = AsyncMock()
    fake_emby_response.status_code = 200
    fake_emby_response.json = lambda: {"User": {"Id": "emby-id-xyz", "Name": "alice"}}
    fake_client = AsyncMock()
    fake_client.post = AsyncMock(return_value=fake_emby_response)

    with patch(
        "services.portal.emby_auth.get_active_media_source",
        new=AsyncMock(return_value={
            "source": "emby",
            "url": "http://fake-emby.local",
            "api_key": "fake-key",
        }),
    ), patch(
        "services.portal.emby_auth.get_internal_client",
        return_value=fake_client,
    ):
        from services.portal.emby_auth import authenticate_emby_user

        # Lowercase input must still match the canonical "Alice".
        result = await authenticate_emby_user(db_session, "alice", "any-password")

    assert result is not None, "Lower-case input should match canonical user"
    assert result["user"].username == "Alice"
    assert result["user"].id == user.id


def test_backoffice_admin_allowlist_follows_env(monkeypatch):
    """The memoised MK_ADMIN_USERS parse must honour a live env change, so
    monkeypatching the allow-list never leaks a stale set between tests."""
    monkeypatch.setenv("MK_ADMIN_USERS", "alice")
    assert is_backoffice_admin("alice")
    assert not is_backoffice_admin("bob")

    monkeypatch.setenv("MK_ADMIN_USERS", "bob")
    assert is_backoffice_admin("bob")
    assert not is_backoffice_admin("alice")


def test_backoffice_admin_allowlist_empty_env_falls_back_to_admin(monkeypatch):
    """An empty / blank / separator-only allow-list must fail safe to {"admin"},
    never an empty set (which would change the backoffice gate semantics)."""
    for raw in ("", "   ", ",", " ; , "):
        monkeypatch.setenv("MK_ADMIN_USERS", raw)
        assert is_backoffice_admin("admin")
        assert not is_backoffice_admin("alice")


def test_backoffice_admin_allowlist_accepts_semicolon_separator(monkeypatch):
    """MK_ADMIN_USERS accepts ';' as a separator alongside ','."""
    monkeypatch.setenv("MK_ADMIN_USERS", "alice;bob")
    assert is_backoffice_admin("alice")
    assert is_backoffice_admin("bob")
    assert not is_backoffice_admin("carol")

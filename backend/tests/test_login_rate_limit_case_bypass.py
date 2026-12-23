"""Brute-force tracking must collapse username casing variants.

Before this fix, the per-username failure counter in ``services.security``
keyed off the raw input string. An attacker could alternate
``AdminUser`` / ``ADMINUSER`` / ``adminuser`` / ``AdMiNuSeR`` and stay
under ``FAIL_BLOCK_THRESHOLD`` on every individual key, defeating the
DB-backed lockout. The IP counter still fired from a single source, but
a distributed attack (botnet / proxy rotator) would have bypassed both.

The fix normalises ``req.username`` (strip + lower) before every
brute-force check and record in ``backend.api.auth.login``, so all casing
variants now resolve to a single rate-limit bucket.
"""
from __future__ import annotations

import httpx
import pytest
from sqlalchemy import delete, select

from core.security import hash_password
from models.security import SecurityAttempt, SecurityBlock
from models.user import User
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
async def test_failures_under_different_casings_share_one_bucket(
    client, db_session, monkeypatch,
):
    """3 failed attempts using 3 distinct casings must collapse into a
    single per-username row family in ``security_attempts``."""
    monkeypatch.setenv("MK_ADMIN_USERS", "AdminUser")
    await _create_mixed_case_admin(db_session)

    for username_variant in ("AdminUser", "ADMINUSER", "adminuser"):
        resp = await client.post("/api/auth/login", json={
            "username": username_variant,
            "password": "WrongPassword!",
        })
        assert resp.status_code == 401, (
            f"variant {username_variant!r} expected 401, got {resp.status_code}"
        )

    failures = (await db_session.execute(
        select(SecurityAttempt).where(SecurityAttempt.success == 0)
    )).scalars().all()
    assert len(failures) == 3
    assert {row.username for row in failures} == {"adminuser"}, (
        f"all 3 failures must collapse to lowercase 'adminuser', "
        f"got {[row.username for row in failures]}"
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("route", ["login", "portal-login"])
async def test_each_spelling_of_an_accent_has_no_tries_of_its_own(client, db_session, monkeypatch, route):
    """A letter then its mark reads the same as the accented letter."""
    monkeypatch.setenv("MK_ADMIN_USERS", "\u00e9lodie")
    db_session.add(User(
        username="\u00e9lodie", hashed_password=hash_password("TestPassword123!"), is_active=True, must_change_password=False,
    ))
    await db_session.commit()

    async def answers(name: str, password: str) -> int:
        with media_server(httpx.Response(401)):
            return (await client.post(f"/api/auth/{route}", json={"username": name, "password": password})).status_code

    assert [await answers(name, "WrongPassword!") for name in ("\u00e9lodie", "e\u0301lodie", "E\u0301LODIE")] == [401] * 3
    # Only the name block may refuse now: the three failures also blocked the address.
    await db_session.execute(delete(SecurityBlock).where(SecurityBlock.username.is_(None)))
    await db_session.commit()

    assert [await answers(name, "TestPassword123!") for name in ("\u00e9lodie", "e\u0301lodie")] == [429, 429]


@pytest.mark.asyncio
async def test_4th_attempt_is_blocked_regardless_of_casing(
    client, db_session, monkeypatch,
):
    """After 3 failed casing variants, the 4th attempt — even with the
    correct password and yet another casing — must be rate-limited
    (429), not authenticated. Confirms the bucket actually gates the
    follow-up call rather than just being logged."""
    monkeypatch.setenv("MK_ADMIN_USERS", "AdminUser")
    await _create_mixed_case_admin(db_session)

    for username_variant in ("AdminUser", "ADMINUSER", "adminuser"):
        resp = await client.post("/api/auth/login", json={
            "username": username_variant,
            "password": "WrongPassword!",
        })
        assert resp.status_code == 401

    # Only the name block may refuse now: the three failures also blocked the address.
    await db_session.execute(delete(SecurityBlock).where(SecurityBlock.username.is_(None)))
    await db_session.commit()

    resp = await client.post("/api/auth/login", json={
        "username": "AdMiNuSeR",
        "password": "TestPassword123!",
    })
    assert resp.status_code == 429, (
        f"4th attempt with another casing must be blocked, "
        f"got {resp.status_code} {resp.json()!r}"
    )

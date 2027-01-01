"""Tests for the automatic deactivation of expired user accounts."""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select, update

from core.security import hash_password, is_token_valid_for_revocation_pivot
from models.portal.audit import AdminAuditLog
from models.portal.profile import UserProfile
from models.user import User
from services.portal import admin_users_expiration


def _utc(days: int) -> datetime:
    return datetime.now(timezone.utc) + timedelta(days=days)


async def _make(db_session, *, username: str, end_days: int | None,
                 emby_id: str | None = "emby-1",
                 emby_disabled: bool | None = False) -> tuple[User, UserProfile]:
    user = User(
        username=username,
        hashed_password=hash_password("dummy"),
        is_active=True,
    )
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)

    profile = UserProfile(
        user_id=user.id,
        display_name=username,
        role="viewer",
        account_active=True,
        access_end_date=_utc(end_days) if end_days is not None else None,
        emby_user_id=emby_id,
        emby_is_disabled=emby_disabled,
    )
    db_session.add(profile)
    await db_session.commit()
    await db_session.refresh(profile)
    return user, profile


@pytest.mark.asyncio
async def test_expire_due_users_deactivates_emby_and_mk(db_session, monkeypatch):
    user, profile = await _make(db_session, username="bob", end_days=-1)
    fake_set = AsyncMock(return_value={"ok": True})
    monkeypatch.setattr(admin_users_expiration, "set_emby_user_enabled", fake_set)

    res = await admin_users_expiration.expire_due_users(db_session)

    assert res["processed"] == 1
    assert res["emby_disabled"] == 1
    assert res["errors"] == []

    fake_set.assert_awaited_once()
    _, kwargs = fake_set.await_args
    assert kwargs["enabled"] is False

    await db_session.refresh(profile)
    await db_session.refresh(user)
    assert profile.account_active is False
    assert profile.emby_is_disabled is True
    assert profile.tokens_invalidated_at is not None
    # A backoffice session minted before the expiry stays dead after a re-activation.
    assert user.tokens_invalidated_at == profile.tokens_invalidated_at
    assert user.is_active is False

    audit = (await db_session.execute(
        AdminAuditLog.__table__.select().where(
            AdminAuditLog.target_user_id == user.id
        )
    )).first()
    assert audit is not None
    assert audit.action == "user.access_expired"


@pytest.mark.asyncio
async def test_expiry_revokes_a_session_renewed_during_the_emby_calls(db_session, monkeypatch):
    user, _ = await _make(db_session, username="carol", end_days=-1)
    renewed = {}

    async def _slow_emby(*_args, **_kwargs):
        renewed["iat"] = datetime.now(timezone.utc).timestamp()  # a refresh lands mid-call
        await asyncio.sleep(0.05)  # Emby answers later
        return {"ok": True}

    monkeypatch.setattr(admin_users_expiration, "set_emby_user_enabled", _slow_emby)
    await admin_users_expiration.expire_due_users(db_session)

    await db_session.refresh(user)
    assert not is_token_valid_for_revocation_pivot(renewed["iat"], user.tokens_invalidated_at)


@pytest.mark.asyncio
async def test_expire_due_users_skips_future_and_idempotent(db_session, monkeypatch):
    """Future expiry is left alone; a second pass is a no-op."""
    await _make(db_session, username="future", end_days=+30)
    user_past, _ = await _make(db_session, username="past", end_days=-2)

    monkeypatch.setattr(
        admin_users_expiration,
        "set_emby_user_enabled",
        AsyncMock(return_value={"ok": True}),
    )

    first = await admin_users_expiration.expire_due_users(db_session)
    assert first["processed"] == 1

    second = await admin_users_expiration.expire_due_users(db_session)
    assert second["processed"] == 0
    assert second["errors"] == []


async def _lines(db_session, user: User) -> list[dict | None]:
    """What the trail says of the end of this access, one line after the other."""
    return list(await db_session.scalars(
        select(AdminAuditLog.payload["emby"]).where(
            AdminAuditLog.target_user_id == user.id, AdminAuditLog.action == "user.access_expired",
        ).order_by(AdminAuditLog.id)
    ))


@pytest.mark.asyncio
@pytest.mark.parametrize("opened_once", [True, False])
async def test_an_account_without_a_link_expires_once(db_session, opened_once):
    """No Emby user to disable: nothing is left to do once it is closed."""
    user, profile = await _make(db_session, username="alice", end_days=-1, emby_id=None, emby_disabled=None)
    profile.account_active = opened_once
    await db_session.commit()

    passes = [(await admin_users_expiration.expire_due_users(db_session))["processed"] for _ in range(3)]

    assert passes == [1, 0, 0]
    assert await _lines(db_session, user) == [None]
    await db_session.refresh(user)
    assert user.is_active is False


@pytest.mark.asyncio
async def test_an_emby_user_not_disabled_yet_is_tried_again_and_the_trail_says_it_once(db_session, monkeypatch):
    user, profile = await _make(db_session, username="alice", end_days=-1)
    down, done = {"error": "network"}, {"ok": True}
    emby = AsyncMock(side_effect=[down, down, done])
    monkeypatch.setattr(admin_users_expiration, "set_emby_user_enabled", emby)
    await admin_users_expiration.expire_due_users(db_session)
    await db_session.refresh(user)
    closed_at = user.tokens_invalidated_at

    for _ in range(3):
        await admin_users_expiration.expire_due_users(db_session)

    assert emby.await_count == 3
    assert await _lines(db_session, user) == [down, done]
    await db_session.refresh(user)
    await db_session.refresh(profile)
    assert (profile.emby_is_disabled, user.tokens_invalidated_at) == (True, closed_at)


@pytest.mark.asyncio
@pytest.mark.parametrize("emby_id", [None, "emby-1"])
async def test_an_account_closed_meanwhile_is_not_closed_again(db_session, monkeypatch, emby_id):
    """The timer and a sign-in can meet on it: the second reads it again once it holds the profile."""
    monkeypatch.setattr(admin_users_expiration, "set_emby_user_enabled", AsyncMock(return_value={"ok": True}))
    user, profile = await _make(db_session, username="alice", end_days=-1, emby_id=emby_id)
    for closed in (
        update(UserProfile).values(account_active=False, emby_is_disabled=True if emby_id else None),
        update(User).values(is_active=False),
    ):
        await db_session.execute(closed.execution_options(synchronize_session=False))
    await db_session.commit()
    assert (profile.account_active, profile.emby_is_disabled, user.is_active) == (True, False, True)

    assert await admin_users_expiration.expire_profile_if_due(db_session, profile, user) is True

    assert (profile.account_active, user.is_active, user.tokens_invalidated_at) == (False, False, None)
    assert await _lines(db_session, user) == []


@pytest.mark.asyncio
@pytest.mark.parametrize("reopens", [True, False], ids=["Emby opens it again", "Emby does not"])
async def test_an_access_extended_while_it_closes_stays_open(db_session, monkeypatch, reopens):
    """The administrator extends it while the media server is asked to close it."""
    user, profile = await _make(db_session, username="alice", end_days=-1)
    asked = []

    async def emby(db, _emby_id, *, enabled):
        asked.append(enabled)
        if not enabled:
            await db.execute(
                update(UserProfile).values(access_end_date=_utc(30)).execution_options(synchronize_session=False)
            )
            await db.commit()
        return {"ok": True} if not enabled or reopens else {"error": "network"}

    monkeypatch.setattr(admin_users_expiration, "set_emby_user_enabled", emby)

    assert await admin_users_expiration.expire_profile_if_due(db_session, profile, user) is False

    assert asked == [False, True]
    await db_session.refresh(profile)
    await db_session.refresh(user)
    assert (profile.account_active, user.is_active, user.tokens_invalidated_at) == (True, True, None)
    # Left closed there, the screen says so and the administrator can open it again.
    assert profile.emby_is_disabled is not reopens
    assert await _lines(db_session, user) == []


@pytest.mark.asyncio
async def test_the_timer_does_not_count_an_access_extended_meanwhile(db_session, monkeypatch):
    await _make(db_session, username="alice", end_days=-1, emby_id=None)
    refresh = db_session.refresh

    async def extended_first(row, *args, **kwargs):
        if isinstance(row, UserProfile):
            await db_session.execute(
                update(UserProfile).values(access_end_date=None).execution_options(synchronize_session=False)
            )
        await refresh(row, *args, **kwargs)

    monkeypatch.setattr(db_session, "refresh", extended_first)

    assert await admin_users_expiration.expire_due_users(db_session) == {"processed": 0, "emby_disabled": 0, "errors": []}


@pytest.mark.asyncio
async def test_expire_emby_failure_still_disables_mk(db_session, monkeypatch):
    """Emby unreachable should not block the MediaKeeper-side deactivation."""
    user, profile = await _make(db_session, username="alice", end_days=-1)
    monkeypatch.setattr(
        admin_users_expiration,
        "set_emby_user_enabled",
        AsyncMock(return_value={"error": "network"}),
    )

    res = await admin_users_expiration.expire_due_users(db_session)
    assert res["processed"] == 1
    assert res["emby_disabled"] == 0
    assert res["errors"] and res["errors"][0]["emby_error"] == "network"

    await db_session.refresh(profile)
    await db_session.refresh(user)
    assert profile.account_active is False
    assert user.is_active is False
    # Emby flag stays as-is — admin can retry from the UI
    assert profile.emby_is_disabled is False


@pytest.mark.asyncio
async def test_expire_profile_if_due_login_gate(db_session, monkeypatch):
    user, profile = await _make(db_session, username="late", end_days=-1)
    monkeypatch.setattr(
        admin_users_expiration,
        "set_emby_user_enabled",
        AsyncMock(return_value={"ok": True}),
    )

    triggered = await admin_users_expiration.expire_profile_if_due(
        db_session, profile, user
    )
    assert triggered is True
    await db_session.refresh(profile)
    assert profile.account_active is False


@pytest.mark.asyncio
async def test_expire_profile_if_due_no_window(db_session):
    user, profile = await _make(db_session, username="noend", end_days=None)
    triggered = await admin_users_expiration.expire_profile_if_due(
        db_session, profile, user
    )
    assert triggered is False
    assert profile.account_active is True

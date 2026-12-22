"""A dev, preprod or test instance never acts outside itself on its own.

It starts from a copy of the production database: its schedule, its access dates
and the members' devices are those of the real one.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, patch

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import StaticPool

from constants.env_vars import MK_INSTANCE_ROLE
from constants.notifications import NOTIF_REQUEST_AVAILABLE
from core.instance_role import (
    instance_role,
    is_production_instance,
    may_reach_outside,
    unattended_work,
)
from core.security import hash_password
from models.base import Base
from models.portal.event import MKNotification
from models.portal.profile import UserProfile
from models.scheduler_task import SchedulerTask, TaskStatus
from models.user import User
from services.background_tasks import BackgroundTaskManager
from services.portal import admin_users_expiration
from services.portal import notifications as bell
from services.portal.push import _dispatch
from services.scheduler import TASK_DEFINITIONS, held_back
from services.scheduler import _scheduler as scheduler_module
from services.scheduler._db import _ensure_tasks_exist
from services.scheduler._scheduler import Scheduler

ACTS_OUTSIDE = {
    "backup_auto", "emby_refresh", "event_room_opening", "expire_users", "fulfill_requests",
    "library_notifications", "notifications", "portal_announcements", "progress_notifications",
    "subtitle_auto",
}
RUN_URL = "/api/scheduler/tasks/{}/run"
WAIT_SECONDS = 5


@pytest.fixture
def role(monkeypatch):
    def become(name: str) -> None:
        monkeypatch.setenv(MK_INSTANCE_ROLE, name)

    monkeypatch.delenv(MK_INSTANCE_ROLE, raising=False)
    return become


@pytest_asyncio.fixture
async def shared_engine():
    """An engine whose sessions, each opened by the scheduler, see one database."""
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield engine
    await engine.dispose()


# ── The role ────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("value", [
    None, "", "  ", '""', "production", "PRODUCTION", " prod ", '"production"', "'prod'", '" Production "',
])
def test_an_instance_is_the_real_one_unless_told_otherwise(role, value):
    if value is not None:
        role(value)
    assert instance_role() == "production"
    assert is_production_instance()
    assert not any(held_back(key) for key in TASK_DEFINITIONS)
    with unattended_work():
        assert may_reach_outside()


@pytest.mark.parametrize("value", [
    "dev", "PreProd", " test ", '"dev"', "staging", "prodution", "pro\"duction",
])
def test_any_other_word_is_a_test_instance(role, value):
    role(value)
    assert not is_production_instance()
    assert {key for key in TASK_DEFINITIONS if held_back(key)} == ACTS_OUTSIDE
    assert may_reach_outside()
    with unattended_work():
        assert not may_reach_outside()


@pytest.mark.parametrize("value", ["preprod", ' "PreProd" ', "'preprod'"])
def test_the_role_is_read_without_what_surrounds_it(role, value):
    role(value)
    assert instance_role() == "preprod"


def test_every_task_says_whether_it_acts_outside():
    assert {key for key, task in TASK_DEFINITIONS.items() if task["acts_outside"]} == ACTS_OUTSIDE
    assert all(isinstance(task["acts_outside"], bool) for task in TASK_DEFINITIONS.values())


# ── The scheduler ───────────────────────────────────────────────────────────

async def _run_everything_due(engine) -> set[str]:
    """Let the scheduler live a day where every task is on and overdue."""
    async with AsyncSession(engine) as db:
        await _ensure_tasks_exist(db)
        for row in await db.scalars(select(SchedulerTask)):
            row.enabled = True
        await db.commit()

    ran: set[str] = set()
    clock = {"now": 0.0}
    real_sleep = asyncio.sleep

    async def fast_sleep(seconds):
        clock["now"] += seconds
        if clock["now"] > 200:
            raise asyncio.CancelledError
        await real_sleep(0)

    async def note(key):
        ran.add(key)

    scheduler = Scheduler(engine)
    loop = asyncio.get_running_loop()
    with (
        patch.object(scheduler, "_run_task", new=note),
        patch.object(scheduler_module.asyncio, "sleep", new=fast_sleep),
        patch.object(loop, "time", new=lambda: clock["now"]),
        pytest.raises(asyncio.CancelledError),
    ):
        await scheduler.run()
    await real_sleep(0)
    return ran


@pytest.mark.asyncio
async def test_production_runs_every_task(role, shared_engine):
    assert await _run_everything_due(shared_engine) == set(TASK_DEFINITIONS)


@pytest.mark.asyncio
async def test_a_test_instance_runs_what_stays_inside_only(role, shared_engine):
    role("dev")
    assert await _run_everything_due(shared_engine) == set(TASK_DEFINITIONS) - ACTS_OUTSIDE


@pytest.mark.asyncio
@pytest.mark.parametrize("name, kept", [("production", True), ("preprod", False)])
async def test_a_click_and_a_run_copied_from_the_real_one_are_forgotten(role, db_session, name, kept):
    role(name)
    db_session.add(SchedulerTask(
        key="expire_users", label="Expire", enabled=True, interval_sec=900,
        last_status=TaskStatus.RUNNING.value, force_run_requested_at=datetime.now(UTC),
    ))
    await db_session.commit()

    await _ensure_tasks_exist(db_session)

    row = await db_session.scalar(select(SchedulerTask).where(SchedulerTask.key == "expire_users"))
    assert (row.force_run_requested_at is not None) is kept
    assert (row.last_status == TaskStatus.RUNNING.value) is kept
    assert row.enabled is True


@pytest.mark.asyncio
@pytest.mark.parametrize("name, key, reaches", [
    ("production", "duplicates_scan", True),
    ("dev", "expire_users", True),
    ("dev", "duplicates_scan", False),
])
async def test_a_launched_task_reaches_outside_once_confirmed(role, shared_engine, name, key, reaches):
    role(name)
    async with AsyncSession(shared_engine) as db:
        db.add(SchedulerTask(
            key=key, label=key, enabled=False, interval_sec=900,
            force_run_requested_at=datetime.now(UTC),
        ))
        await db.commit()
    seen: list[bool] = []
    scheduler = Scheduler(shared_engine)

    async def note(_key):
        await asyncio.sleep(0)
        seen.append(may_reach_outside())

    with patch.object(scheduler, "_run_task", new=note), unattended_work():
        await scheduler._consume_force_run_requests()
        await asyncio.wait_for(asyncio.gather(*scheduler._launched), WAIT_SECONDS)

    assert seen == [reaches]


def test_a_failed_launch_promises_no_new_attempt(role):
    role("dev")
    scheduler = Scheduler(engine=None)
    scheduler._apply_run_outcome("backup_auto", "OSError")
    assert scheduler._timers == {}


def test_the_log_names_the_role_and_the_tasks(role, caplog):
    with caplog.at_level(logging.INFO, logger="mediakeeper.scheduler"):
        Scheduler._log_instance_role()
        assert caplog.records == []

        role("preprod")
        Scheduler._log_instance_role()
        assert [record.levelname for record in caplog.records] == ["INFO"]
        assert "preprod" in caplog.text
        assert all(key in caplog.text for key in ACTS_OUTSIDE)

        caplog.clear()
        role("prodution")
        Scheduler._log_instance_role()
        assert [record.levelname for record in caplog.records] == ["WARNING", "INFO"]
        assert "MK_INSTANCE_ROLE=prodution" in caplog.text


# ── The API ─────────────────────────────────────────────────────────────────

@pytest_asyncio.fixture
async def admin_client(client, admin_user, db_session, monkeypatch):
    monkeypatch.setenv("MK_ADMIN_USERS", "admin")
    await _ensure_tasks_exist(db_session)
    signed_in = await client.post(
        "/api/auth/login", json={"username": "admin", "password": "TestPassword123!"},
    )
    assert signed_in.status_code == 200, signed_in.text
    return client


async def _asked(db_session, key: str) -> bool:
    asked_at = await db_session.scalar(
        select(SchedulerTask.force_run_requested_at).where(SchedulerTask.key == key)
    )
    return asked_at is not None


@pytest.mark.asyncio
@pytest.mark.parametrize("body", [None, {}, {"confirmed": False}])
async def test_a_held_back_task_is_not_launched_unconfirmed(admin_client, db_session, role, body):
    role("dev")
    refused = await admin_client.post(RUN_URL.format("expire_users"), json=body)
    assert refused.status_code == 409
    assert refused.json()["detail"] == "task_run_unconfirmed"
    assert not await _asked(db_session, "expire_users")


@pytest.mark.asyncio
async def test_a_held_back_task_is_launched_once_confirmed(admin_client, db_session, role):
    role("dev")
    accepted = await admin_client.post(RUN_URL.format("expire_users"), json={"confirmed": True})
    assert accepted.status_code == 200, accepted.text
    assert await _asked(db_session, "expire_users")


@pytest.mark.asyncio
@pytest.mark.parametrize("name, key", [("production", "expire_users"), ("dev", "watchlist_scan")])
async def test_no_other_launch_asks_for_a_confirmation(admin_client, db_session, role, name, key):
    role(name)
    accepted = await admin_client.post(RUN_URL.format(key))
    assert accepted.status_code == 200, accepted.text
    assert await _asked(db_session, key)


@pytest.mark.asyncio
@pytest.mark.parametrize("name, status", [("production", 200), ("dev", 409)])
@pytest.mark.parametrize("method, path, body", [
    ("PATCH", "", {"enabled": True}), ("PATCH", "", {"interval_sec": 1800}), ("POST", "/reset", None),
])
async def test_the_settings_of_a_held_back_task_are_locked(
    admin_client, db_session, role, name, status, method, path, body,
):
    role(name)
    row = await db_session.scalar(select(SchedulerTask).where(SchedulerTask.key == "expire_users"))
    row.enabled, row.interval_sec = False, 1234
    await db_session.commit()

    answer = await admin_client.request(method, f"/api/scheduler/tasks/expire_users{path}", json=body)

    assert answer.status_code == status, answer.text
    await db_session.refresh(row)
    assert ((row.enabled, row.interval_sec) == (False, 1234)) is (status == 409)
    if status == 409:
        assert answer.json()["detail"] == "task_held_back"


@pytest.mark.asyncio
@pytest.mark.parametrize("name, held", [("production", set()), ("test", ACTS_OUTSIDE)])
async def test_the_list_says_which_tasks_are_held_back(admin_client, role, name, held):
    role(name)
    tasks = (await admin_client.get("/api/scheduler/tasks")).json()
    assert {task["key"] for task in tasks if task["held_back"]} == held


@pytest.mark.asyncio
@pytest.mark.parametrize("name, production", [("production", True), ("dev", False)])
async def test_the_instance_tells_its_role(admin_client, role, name, production):
    role(name)
    answer = await admin_client.get("/api/system/instance")
    assert answer.json() == {"role": name, "production": production}


@pytest.mark.asyncio
async def test_the_role_is_for_administrators(client):
    assert (await client.get("/api/system/instance")).status_code == 401


# ── The phones ──────────────────────────────────────────────────────────────

@pytest.mark.asyncio
@pytest.mark.parametrize("name, unattended, sent", [
    ("production", True, 1), ("dev", False, 1), ("dev", True, 0),
])
async def test_what_a_test_instance_writes_on_its_own_stays_on_the_bell(
    db_session, make_user, role, name, unattended, sent,
):
    role(name)
    alice = await make_user("alice", role="user")
    payload = {"tmdb_id": 12345, "media_type": "movie", "title": "Test Movie", "request_id": 7}
    with patch.object(_dispatch, "_deliver", new=AsyncMock()) as deliver, unattended_work(unattended):
        await bell.create(db_session, alice.id, NOTIF_REQUEST_AVAILABLE, payload)
        await db_session.commit()

    assert deliver.call_count == sent
    assert await db_session.scalar(select(MKNotification.type)) == NOTIF_REQUEST_AVAILABLE


@pytest.mark.asyncio
async def test_every_background_loop_is_unattended(role, shared_engine, monkeypatch):
    role("dev")
    seen: dict[str, bool] = {}
    manager = BackgroundTaskManager(shared_engine)

    async def note(name, _loop, restart_delay=5.0):
        seen[name] = may_reach_outside()

    async def read_logs(_db):
        seen["first log read"] = may_reach_outside()

    monkeypatch.setattr(manager, "_supervised", note)
    monkeypatch.setattr("services.background_tasks.fetch_and_store_emby_logs", read_logs)

    await manager.start()
    loops = len(manager._tasks)
    await asyncio.wait_for(asyncio.gather(*manager._tasks), WAIT_SECONDS)
    await manager.stop()

    assert len(seen) == loops + 1
    assert set(seen.values()) == {False}
    assert may_reach_outside()


# ── The access dates ────────────────────────────────────────────────────────

async def _expired_member(db_session) -> tuple[UserProfile, User]:
    user = User(username="bob", hashed_password=hash_password("dummy"), is_active=True)
    db_session.add(user)
    await db_session.flush()
    profile = UserProfile(
        user_id=user.id, display_name="Bob", role="viewer", account_active=True,
        access_end_date=datetime.now(UTC) - timedelta(days=1),
        emby_user_id="emby-1", emby_is_disabled=False,
    )
    db_session.add(profile)
    await db_session.commit()
    return profile, user


@pytest.mark.asyncio
@pytest.mark.parametrize("name, disabled", [("production", True), ("preprod", False)])
async def test_signing_in_past_a_copied_date_leaves_the_media_server_alone(
    db_session, role, monkeypatch, name, disabled,
):
    role(name)
    disable = AsyncMock(return_value={"ok": True})
    monkeypatch.setattr(admin_users_expiration, "set_emby_user_enabled", disable)
    profile, user = await _expired_member(db_session)

    assert await admin_users_expiration.expire_profile_if_due(db_session, profile, user) is True

    assert disable.await_count == int(disabled)
    await db_session.refresh(profile)
    await db_session.refresh(user)
    assert profile.emby_is_disabled is disabled
    assert (profile.account_active, user.is_active) == (False, False)


@pytest.mark.asyncio
@pytest.mark.parametrize("unattended, calls", [(True, 0), (False, 1)])
async def test_the_expiry_task_only_disables_an_account_once_confirmed(
    db_session, role, monkeypatch, unattended, calls,
):
    role("dev")
    disable = AsyncMock(return_value={"ok": True})
    monkeypatch.setattr(admin_users_expiration, "set_emby_user_enabled", disable)
    await _expired_member(db_session)

    with unattended_work(unattended):
        await admin_users_expiration.expire_due_users(db_session)

    assert disable.await_count == calls

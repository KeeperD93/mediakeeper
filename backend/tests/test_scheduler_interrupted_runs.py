"""A run cut short by a stop leaves its row "running": the process that runs the
tasks clears it as it starts, or a task switched off could never be launched again."""
from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.env_vars import MK_INSTANCE_ROLE
from models.scheduler_task import SchedulerTask, TaskStatus
from services import background_tasks
from services.background_tasks import BackgroundTaskManager
from services.scheduler import forget_interrupted_runs
from services.scheduler._db import _ensure_tasks_exist

RUNNING, OK, ERROR = TaskStatus.RUNNING.value, TaskStatus.OK.value, TaskStatus.ERROR.value
WAIT_SECONDS = 5


def _row(key: str, status: str | None, *, enabled: bool = False) -> SchedulerTask:
    return SchedulerTask(key=key, label=key, enabled=enabled, interval_sec=900, last_status=status)


async def _statuses(db) -> dict[str, str | None]:
    rows = await db.execute(select(SchedulerTask.key, SchedulerTask.last_status))
    return {key: status for key, status in rows}


@pytest_asyncio.fixture
async def engine(db_session):
    """The engine of the test database: the manager opens sessions of its own on it."""
    db_session.add_all([
        _row("backup_auto", RUNNING), _row("watchlist_scan", RUNNING, enabled=True),
        _row("log_cleanup", OK, enabled=True), _row("emby_refresh", ERROR),
    ])
    await db_session.commit()
    return db_session.bind


async def _start(engine, monkeypatch) -> list[str]:
    """Start the background work, its loops only giving their name."""
    manager = BackgroundTaskManager(engine)
    started: list[str] = []

    async def note(name, _loop, restart_delay=5.0):
        started.append(name)

    monkeypatch.setattr(manager, "_supervised", note)
    monkeypatch.setattr(background_tasks, "fetch_and_store_emby_logs", AsyncMock())
    await manager.start()
    await asyncio.wait_for(asyncio.gather(*manager._tasks), WAIT_SECONDS)
    await manager.stop()
    return started


@pytest.mark.asyncio
@pytest.mark.parametrize("role", ["production", "dev"])
async def test_starting_clears_the_runs_cut_short_and_nothing_else(engine, monkeypatch, role):
    monkeypatch.setenv(MK_INSTANCE_ROLE, role)

    assert "scheduler" in await _start(engine, monkeypatch)

    async with AsyncSession(engine) as db:
        assert await _statuses(db) == {
            "backup_auto": None, "watchlist_scan": None, "log_cleanup": OK, "emby_refresh": ERROR,
        }


@pytest.mark.asyncio
async def test_the_background_work_starts_even_when_the_runs_cannot_be_cleared(engine, monkeypatch):
    monkeypatch.setattr(
        background_tasks, "forget_interrupted_runs", AsyncMock(side_effect=OSError("database away")),
    )
    assert "scheduler" in await _start(engine, monkeypatch)


@pytest.mark.asyncio
@pytest.mark.parametrize("role", ["production", "dev"])
async def test_a_scheduler_restarted_in_the_same_process_leaves_the_runs_alone(engine, monkeypatch, role):
    """The runs its predecessor launched go on without it."""
    monkeypatch.setenv(MK_INSTANCE_ROLE, role)
    async with AsyncSession(engine) as db:
        await _ensure_tasks_exist(db)
        statuses = await _statuses(db)
    assert (statuses["backup_auto"], statuses["watchlist_scan"]) == (RUNNING, RUNNING)


@pytest.mark.asyncio
async def test_a_task_switched_off_can_be_launched_again(client, admin_user, db_session, monkeypatch):
    monkeypatch.setenv("MK_ADMIN_USERS", "admin")
    db_session.add(_row("backup_auto", RUNNING))
    await db_session.commit()
    signed_in = await client.post(
        "/api/auth/login", json={"username": "admin", "password": "TestPassword123!"},
    )
    assert signed_in.status_code == 200, signed_in.text
    launch = "/api/scheduler/tasks/backup_auto/run"

    assert (await client.post(launch)).json()["detail"] == "task_already_running"
    await forget_interrupted_runs(db_session)
    assert (await client.post(launch)).status_code == 200

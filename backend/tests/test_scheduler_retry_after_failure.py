"""Retry schedule of a scheduler task that fails.

The dispatch loop arms a full interval before launching a task, and
``last_run`` is stamped at launch, not on success. A failed attempt therefore
used to count as a run twice over: the timer was already one interval out, and
a restart saw the stamp and waited too. These tests pin the short retry ladder
that replaces the interval on failure, the return to the interval on recovery,
and the catch-up a restart now performs.
"""
import asyncio
from datetime import date, datetime, timedelta, timezone
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import StaticPool

from models.base import Base
from models.scheduler_task import SchedulerTask, TaskStatus
from services.scheduler import _scheduler as scheduler_module
from services.scheduler._scheduler import Scheduler

DAY_SEC = 86400
KEY = "watchlist_scan"


def _scheduler(interval_sec: int = DAY_SEC, key: str = KEY) -> Scheduler:
    # ``_apply_run_outcome`` only reads in-memory config and timers.
    sched = Scheduler(engine=None)
    sched._config = {key: {"enabled": True, "interval_sec": interval_sec}}
    return sched


def _delay_armed(sched: Scheduler, key: str = KEY) -> float:
    """Seconds between now and the instant the timer points to."""
    return sched._timers[key] - asyncio.get_event_loop().time()


# Failure: the short ladder replaces the interval


@pytest.mark.asyncio
async def test_a_failure_arms_the_first_retry_step():
    sched = _scheduler()
    sched._timers[KEY] = asyncio.get_event_loop().time() + DAY_SEC

    sched._apply_run_outcome(KEY, "ConnectionError")

    assert _delay_armed(sched) == pytest.approx(300, abs=5)


@pytest.mark.asyncio
async def test_consecutive_failures_climb_the_ladder_then_hold():
    sched = _scheduler()

    armed = []
    for _ in range(5):
        sched._apply_run_outcome(KEY, "ConnectionError")
        armed.append(round(_delay_armed(sched)))

    # 5 min, 15 min, 30 min, then 30 min for as long as it keeps failing.
    assert armed == pytest.approx([300, 900, 1800, 1800, 1800], abs=5)


@pytest.mark.asyncio
async def test_a_retry_is_never_slower_than_the_task_interval():
    """A task that already runs every minute keeps its own pace."""
    sched = _scheduler(interval_sec=60)

    sched._apply_run_outcome(KEY, "ConnectionError")

    assert _delay_armed(sched) == pytest.approx(60, abs=5)


@pytest.mark.asyncio
async def test_a_failed_daily_task_may_run_again_the_same_day():
    """The calendar day is not spent by an attempt that achieved nothing."""
    sched = _scheduler()
    today = date(2026, 6, 18)
    sched._cadence_last_date[KEY] = today

    sched._apply_run_outcome(KEY, "ConnectionError")

    assert sched._daily_cadence_ok(KEY, today) is True


# Recovery and plain success


@pytest.mark.asyncio
async def test_a_success_after_failures_restores_the_interval():
    sched = _scheduler()
    sched._apply_run_outcome(KEY, "ConnectionError")
    sched._apply_run_outcome(KEY, "ConnectionError")

    sched._apply_run_outcome(KEY, None)

    assert _delay_armed(sched) == pytest.approx(DAY_SEC, abs=5)
    assert KEY not in sched._retry_step


@pytest.mark.asyncio
async def test_a_success_with_no_failure_behind_it_leaves_the_timer_alone():
    """A manual run that works must not shift the regular schedule."""
    sched = _scheduler()
    planned = asyncio.get_event_loop().time() + 4242
    sched._timers[KEY] = planned

    sched._apply_run_outcome(KEY, None)

    assert sched._timers[KEY] == planned


@pytest.mark.asyncio
async def test_the_ladder_restarts_from_the_first_step_after_a_recovery():
    sched = _scheduler()
    for _ in range(3):
        sched._apply_run_outcome(KEY, "ConnectionError")
    sched._apply_run_outcome(KEY, None)

    sched._apply_run_outcome(KEY, "ConnectionError")

    assert _delay_armed(sched) == pytest.approx(300, abs=5)


# Restart: a failed attempt no longer counts as a run


@pytest_asyncio.fixture
async def shared_engine():
    """Engine where every connection sees the same in-memory DB."""
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    try:
        yield engine
    finally:
        await engine.dispose()


async def _seed(engine, status: str) -> None:
    """One task row that ran an hour ago and ended on ``status``."""
    async with AsyncSession(engine, expire_on_commit=False) as db:
        db.add(SchedulerTask(
            key=KEY,
            label="Scan Watchlist",
            enabled=True,
            interval_sec=DAY_SEC,
            last_run=datetime.now(timezone.utc) - timedelta(hours=1),
            last_status=status,
        ))
        await db.commit()


@pytest.mark.asyncio
async def test_a_restart_retries_a_task_whose_last_attempt_failed(shared_engine):
    await _seed(shared_engine, TaskStatus.ERROR.value)
    sched = _scheduler()
    sched._engine = shared_engine

    await sched._init_timers()

    assert _delay_armed(sched) == pytest.approx(60, abs=5)


@pytest.mark.asyncio
async def test_a_restart_keeps_the_interval_after_a_successful_run(shared_engine):
    await _seed(shared_engine, TaskStatus.OK.value)
    sched = _scheduler()
    sched._engine = shared_engine

    await sched._init_timers()

    # An hour of the day already elapsed, so the rest of it remains.
    assert _delay_armed(sched) == pytest.approx(DAY_SEC - 3600, abs=30)


# The database can be away for a moment, as a task starts or as it ends


def _is_away_for(monkeypatch, step: str, times: int) -> None:
    """``step`` cannot reach the database that many times, then works."""
    real, tries = getattr(scheduler_module, step), iter(range(times))

    async def reaches(*args):
        if next(tries, None) is not None:
            raise ConnectionRefusedError("the database is restarting")
        await real(*args)

    monkeypatch.setattr(scheduler_module, step, reaches)


async def _row(engine) -> tuple[str, str | None, int]:
    async with AsyncSession(engine) as db:
        columns = SchedulerTask.last_status, SchedulerTask.last_error, SchedulerTask.run_count
        return tuple((await db.execute(select(*columns).where(SchedulerTask.key == KEY))).one())


@pytest.fixture
def told(monkeypatch) -> AsyncMock:
    alert = AsyncMock()
    monkeypatch.setattr(scheduler_module, "alert_outage", alert)
    return alert


@pytest.mark.asyncio
async def test_a_task_that_cannot_start_is_tried_again_and_told_of(shared_engine, monkeypatch, told):
    await _seed(shared_engine, TaskStatus.OK.value)
    _is_away_for(monkeypatch, "_mark_running", 1)
    sched, handler = _scheduler(), AsyncMock()
    sched._engine = shared_engine

    await sched._exec_task(KEY, {"handler": handler})

    handler.assert_not_awaited()
    told.assert_awaited_once()
    assert _delay_armed(sched) == pytest.approx(300, abs=5)
    assert await _row(shared_engine) == (TaskStatus.ERROR.value, "ConnectionRefusedError", 1)

    await sched._exec_task(KEY, {"handler": handler})

    handler.assert_awaited_once()
    assert _delay_armed(sched) == pytest.approx(DAY_SEC, abs=5)
    assert await _row(shared_engine) == (TaskStatus.OK.value, None, 2)


@pytest.mark.asyncio
@pytest.mark.parametrize("fails", [None, ValueError("test")])
async def test_an_end_that_cannot_be_written_is_once_the_database_is_back(shared_engine, monkeypatch, told, fails):
    await _seed(shared_engine, TaskStatus.OK.value)
    _is_away_for(monkeypatch, "_mark_done", 2)
    sched = _scheduler()
    sched._engine = shared_engine

    await sched._exec_task(KEY, {"handler": AsyncMock(side_effect=fails)})

    # One that failed is tried again whatever became of its row.
    assert (KEY in sched._timers) == bool(fails)
    for _ in range(2):
        assert (await _row(shared_engine))[0] == TaskStatus.RUNNING.value
        await sched._write_missing_ends()
    ended = (TaskStatus.ERROR.value, "ValueError", 1) if fails else (TaskStatus.OK.value, None, 1)
    assert await _row(shared_engine) == ended
    await sched._write_missing_ends()
    assert await _row(shared_engine) == ended


@pytest.mark.asyncio
async def test_the_end_of_a_run_is_not_written_over_the_next_one(shared_engine, monkeypatch, told):
    await _seed(shared_engine, TaskStatus.OK.value)
    _is_away_for(monkeypatch, "_mark_done", 1)
    sched = _scheduler()
    sched._engine = shared_engine
    await sched._exec_task(KEY, {"handler": AsyncMock(side_effect=ValueError("test"))})

    async def meanwhile(_db) -> None:
        await sched._write_missing_ends()
        assert (await _row(shared_engine))[0] == TaskStatus.RUNNING.value

    monkeypatch.setitem(scheduler_module.TASK_DEFINITIONS, KEY, {"handler": meanwhile})
    await sched._run_task(KEY)

    assert await _row(shared_engine) == (TaskStatus.OK.value, None, 1)

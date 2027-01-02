"""A server that starts with the wrong date: a last run told for tomorrow, or for years from now.

The wait of each task is counted once, as the process starts. Counted from a date still to come, it
lasted until that date, whatever the clock said afterwards, and the page showed nothing of it.
"""
import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from core.datetimes import assume_utc
from models.scheduler_task import SchedulerTask, TaskStatus
from services.scheduler import _scheduler as scheduler_module
from services.scheduler._scheduler import Scheduler

HOUR, DAY = 3600, 86400
KEY = "gdpr_purge"
TODAY = datetime(2027, 3, 1, 3, tzinfo=UTC)


@pytest.fixture
def clock(monkeypatch):
    """The date the server believes in, moved with the time that passes."""
    class Clock(datetime):
        today = TODAY

        @classmethod
        def now(cls, tz=None):
            return cls.today

    monkeypatch.setattr(scheduler_module, "datetime", Clock)
    return Clock


async def _ran(db, at: datetime, status: str = TaskStatus.OK.value) -> None:
    db.add(SchedulerTask(key=KEY, label=KEY, enabled=True, interval_sec=DAY, last_run=at, last_status=status))
    await db.commit()


async def _waits(db) -> float:
    """How long the task waits, started now."""
    scheduler = Scheduler(db.bind)
    scheduler._config = {KEY: {"enabled": True, "interval_sec": DAY}}
    await scheduler._init_timers()
    return scheduler._timers[KEY] - asyncio.get_running_loop().time()


async def _last_run(db) -> datetime:
    return assume_utc(await db.scalar(select(SchedulerTask.last_run).execution_options(populate_existing=True)))


@pytest.mark.parametrize("ahead", [timedelta(minutes=5), timedelta(days=30), timedelta(days=365 * 27)])
async def test_a_last_run_still_to_come_waits_for_one_interval_at_most(db_session, clock, ahead):
    await _ran(db_session, TODAY + ahead)

    assert await _waits(db_session) == pytest.approx(DAY, abs=5)


async def test_a_server_restarted_every_day_still_runs_its_daily_tasks(db_session, clock):
    """Counted from now and forgotten, the date to come would put the run off at each start."""
    await _ran(db_session, TODAY + timedelta(days=30))
    await _waits(db_session)
    assert await _last_run(db_session) == TODAY

    clock.today = TODAY + timedelta(hours=20)
    assert await _waits(db_session) == pytest.approx(4 * HOUR, abs=5)


async def test_a_clock_years_late_then_set_right_keeps_the_task_going(db_session, clock):
    """Started in the year 2000, before the network gave the date."""
    await _ran(db_session, TODAY)
    clock.today = datetime(2000, 1, 1, tzinfo=UTC)
    assert await _waits(db_session) == pytest.approx(DAY, abs=5)

    clock.today = TODAY + timedelta(hours=1)
    assert await _waits(db_session) == pytest.approx(60, abs=5)


async def test_a_last_run_in_the_past_is_left_as_it_is(db_session, clock):
    await _ran(db_session, TODAY - timedelta(hours=1))

    assert await _waits(db_session) == pytest.approx(DAY - HOUR, abs=5)
    assert await _last_run(db_session) == TODAY - timedelta(hours=1)

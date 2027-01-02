"""A task that never ends, as on a network share that froze, no longer holds the others for good."""
import asyncio
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select

from constants.background_jobs import TASK_CUT_SHORT
from models.scheduler_task import SchedulerTask, TaskStatus
from services.healthcheck import scan as health_scan
from services.scheduler import TASK_DEFINITIONS
from services.scheduler import _scheduler as scheduler_module
from services.scheduler._scheduler import Scheduler
from services.watchlist_scanner import _state as watchlist_state
from services.watchlist_scanner import scan as watchlist_scan

WAIT_SECONDS = 20
DAY = 86400
STUCK, NEXT = "healthcheck_scan", "fulfill_requests"


async def _never_ends(*_args, **_kwargs):
    await asyncio.Event().wait()


@pytest.fixture
def told(monkeypatch) -> AsyncMock:
    alert = AsyncMock()
    monkeypatch.setattr(scheduler_module, "alert_outage", alert)
    return alert


@pytest.fixture
async def scheduler(db_session, monkeypatch):
    """The real queue, where a task gets a fraction of a second."""
    db_session.add_all(SchedulerTask(key=key, label=key, enabled=True, interval_sec=DAY) for key in TASK_DEFINITIONS)
    await db_session.commit()
    monkeypatch.setattr(scheduler_module, "time_limit", lambda _defn: 0.2)
    scheduler = Scheduler(db_session.bind)
    scheduler._config = {key: {"enabled": True, "interval_sec": DAY} for key in TASK_DEFINITIONS}
    return scheduler


def _does(monkeypatch, key: str, handler) -> None:
    monkeypatch.setitem(TASK_DEFINITIONS, key, {**TASK_DEFINITIONS[key], "handler": handler})


async def _status(db, key: str) -> tuple[str | None, str | None]:
    columns = select(SchedulerTask.last_status, SchedulerTask.last_error).where(SchedulerTask.key == key)
    return tuple((await db.execute(columns)).one())


async def test_a_task_that_never_ends_is_cut_told_of_and_the_next_one_runs(db_session, scheduler, monkeypatch, told):
    following = AsyncMock()
    _does(monkeypatch, STUCK, _never_ends)
    _does(monkeypatch, NEXT, following)

    async with asyncio.timeout(WAIT_SECONDS):
        await asyncio.gather(scheduler._run_task(STUCK), scheduler._run_task(NEXT))

    following.assert_awaited_once()
    told.assert_awaited_once()
    assert told.await_args.args[1:] == (STUCK, {"task": STUCK, "error": TASK_CUT_SHORT})
    assert await _status(db_session, STUCK) == (TaskStatus.ERROR.value, TASK_CUT_SHORT)


@pytest.mark.parametrize("usual_wait, waits", [(DAY, DAY), (0, 3600)])
async def test_a_task_that_was_cut_leaves_the_queue_to_the_others(scheduler, monkeypatch, told, usual_wait, waits):
    """Tried again five minutes later, it would hold the queue for most of the day: its usual turn, or as long
    as it was given when that comes sooner."""
    _does(monkeypatch, STUCK, _never_ends)
    monkeypatch.setattr(scheduler_module, "time_limit", lambda _defn: 3600)
    moments = asyncio.get_running_loop()
    scheduler._timers[STUCK] = moments.time() + usual_wait
    run = asyncio.create_task(scheduler._run_task(STUCK))
    monkeypatch.setattr(asyncio, "timeout", lambda _limit, timeout=asyncio.timeout: timeout(0.2))
    await asyncio.wait_for(run, WAIT_SECONDS)
    assert scheduler._timers[STUCK] - moments.time() == pytest.approx(waits, abs=5)


async def test_a_task_whose_own_question_timed_out_is_tried_again_soon(scheduler, monkeypatch, told):
    _does(monkeypatch, STUCK, AsyncMock(side_effect=TimeoutError))
    await scheduler._run_task(STUCK)
    assert scheduler._timers[STUCK] - asyncio.get_running_loop().time() == pytest.approx(300, abs=5)


async def test_closing_the_accesses_does_not_wait_for_a_long_task(scheduler, monkeypatch, told):
    monkeypatch.setattr(scheduler_module, "time_limit", lambda _defn: WAIT_SECONDS)
    closing = AsyncMock()
    _does(monkeypatch, STUCK, _never_ends)
    _does(monkeypatch, "expire_users", closing)
    long = asyncio.create_task(scheduler._run_task(STUCK))
    await asyncio.sleep(0.1)
    async with asyncio.timeout(WAIT_SECONDS / 2):
        await scheduler._run_task("expire_users")
    closing.assert_awaited_once()
    assert not long.done()
    long.cancel()
    await asyncio.gather(long, return_exceptions=True)


@pytest.mark.parametrize("key, module, step, is_running", [
    ("healthcheck_scan", health_scan, "_load_config", lambda: health_scan.get_scan_status()["running"]),
    ("watchlist_scan", watchlist_scan, "_get_all_emby_series", lambda: watchlist_state.get_scan_status()["running"]),
])
async def test_a_scan_that_was_cut_can_be_asked_for_again(scheduler, monkeypatch, told, key, module, step, is_running):
    """It kept saying it was under way: every later scan answered that one was running already, and did nothing."""
    monkeypatch.setattr(module, step, _never_ends)
    async with asyncio.timeout(WAIT_SECONDS):
        await scheduler._run_task(key)
    assert not is_running()


def test_a_frequent_task_gets_an_hour_and_the_others_six():
    limits = {key: scheduler_module.time_limit(defn) for key, defn in TASK_DEFINITIONS.items()}
    assert limits["subtitle_auto"] == limits["fulfill_requests"] == 3600
    assert limits["backup_auto"] == limits["emby_full_scan"] == 6 * 3600

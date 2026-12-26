"""What fails again and again is announced once per outage, not once per try.

A failed task is tried again every half hour, a little more than the silence between two alerts
of the same kind: every try got through. The scheduler and the alerts are the real ones; the
clock, the tasks and Discord are not.
"""
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from services import background_tasks
from services.backup.pg_dump import dump_database
from services.monitoring import reset_debounce_state, webhook
from services.scheduler import _scheduler
from services.scheduler._scheduler import Scheduler

MINUTE, HOUR, DAY = 60, 3600, 86400


class Channel:
    """The monitoring channel, and the clock it is read at."""

    def __init__(self):
        self.now = 1000.0
        self.reachable = True
        self.told: list[dict] = []
        self.told_at: list[float] = []

    async def receive(self, _url: str, payload: dict) -> bool:
        if not self.reachable:
            raise OSError("no network")
        self.told_at.append(self.now)
        self.told.append({field["name"]: field["value"] for field in payload["embeds"][0]["fields"]})
        return True

    def about(self, name: str) -> list[str]:
        return [alert[name] for alert in self.told if name in alert]


@pytest.fixture
def channel(monkeypatch):
    channel = Channel()
    monkeypatch.setenv("MK_DISCORD_ALERT_WEBHOOK", "https://discord.com/api/webhooks/1/x")
    monkeypatch.setattr(webhook, "send_discord_webhook", channel.receive)
    monkeypatch.setattr(webhook, "_now", lambda: channel.now)
    reset_debounce_state()
    yield channel
    reset_debounce_state()


@pytest.fixture
def tasks(channel, monkeypatch):
    """Runs a task as the scheduler does, then waits until its next try."""
    session = AsyncMock()
    session.__aexit__.return_value = False
    monkeypatch.setattr(_scheduler, "AsyncSession", lambda *_, **__: session)
    monkeypatch.setattr(_scheduler, "_mark_running", AsyncMock())
    monkeypatch.setattr(_scheduler, "_mark_done", AsyncMock())
    monkeypatch.setattr("services.scheduler._progress.set_setting", AsyncMock())
    scheduler = Scheduler(engine=None)

    async def run(key: str, *, fails: bool, on: Scheduler = scheduler) -> None:
        on._config[key] = {"enabled": True, "interval_sec": DAY}
        on._timers[key] = asyncio.get_running_loop().time() + DAY
        await on._exec_task(key, {"handler": AsyncMock(side_effect=ConnectionError if fails else None)})
        # The next try is timed from the end of this one, which took a little.
        channel.now += on._timers[key] - asyncio.get_running_loop().time() + 20

    return run


async def test_a_day_of_failures_makes_one_alert(channel, tasks):
    end, tries = channel.now + DAY, 0
    while channel.now < end:
        await tasks("watchlist_scan", fails=True)
        tries += 1

    assert tries > 40
    assert channel.told == [{"version": channel.told[0]["version"], "task": "watchlist_scan", "error": "ConnectionError"}]


async def test_another_task_failing_within_the_half_hour_is_announced(channel, tasks):
    await tasks("watchlist_scan", fails=True)
    channel.now += MINUTE
    await tasks("backup_auto", fails=True)

    assert channel.about("task") == ["watchlist_scan", "backup_auto"]


async def test_a_failure_after_a_success_is_another_outage(channel, tasks):
    for fails in (True, True, False, True, True):
        await tasks("watchlist_scan", fails=fails)

    assert channel.about("task") == ["watchlist_scan"] * 2


async def test_a_task_switched_off_during_its_outage_is_told_again_once_it_is_back(channel, tasks, monkeypatch):
    scheduler, config = Scheduler(engine=None), {"watchlist_scan": {"enabled": True, "interval_sec": DAY}}
    monkeypatch.setattr(_scheduler, "_load_tasks", AsyncMock(return_value=config))
    for is_on in (True, False, True):
        config["watchlist_scan"]["enabled"] = is_on
        await scheduler._reload_config()
        channel.now += DAY
        if is_on:
            await tasks("watchlist_scan", fails=True, on=scheduler)

    assert channel.about("task") == ["watchlist_scan"] * 2


async def test_reading_the_settings_again_ends_no_outage(channel, tasks, monkeypatch):
    scheduler, config = Scheduler(engine=None), {"watchlist_scan": {"enabled": True, "interval_sec": DAY}}
    monkeypatch.setattr(_scheduler, "_load_tasks", AsyncMock(return_value=config))
    for _ in range(5):
        await scheduler._reload_config()
        await tasks("watchlist_scan", fails=True, on=scheduler)

    assert channel.about("task") == ["watchlist_scan"]


async def test_an_alert_that_did_not_leave_is_sent_by_a_later_try(channel, tasks):
    """The network is often what is down: the first failure cannot tell anybody."""
    channel.reachable = False
    for _ in range(4):
        await tasks("watchlist_scan", fails=True)
    channel.reachable = True
    for _ in range(4):
        await tasks("watchlist_scan", fails=True)

    assert channel.about("task") == ["watchlist_scan"]


async def test_an_outage_that_starts_during_the_silence_is_announced_after_it(channel, tasks):
    """The task recovers for a few minutes, then fails for good: the first alert was about the
    failure that ended."""
    await tasks("watchlist_scan", fails=True)
    await tasks("watchlist_scan", fails=False)
    channel.now -= DAY  # launched by hand soon after
    for _ in range(6):
        await tasks("watchlist_scan", fails=True)

    assert channel.about("task") == ["watchlist_scan"] * 2
    first, second = channel.told_at
    assert 30 * MINUTE <= second - first < HOUR


async def test_a_restart_during_an_outage_announces_it_once_more(channel, tasks):
    """What is announced is kept in memory: an alert never needs the database."""
    await tasks("watchlist_scan", fails=True)
    reset_debounce_state()
    for _ in range(3):
        await tasks("watchlist_scan", fails=True, on=Scheduler(engine=None))

    assert channel.about("task") == ["watchlist_scan"] * 2


async def test_a_database_dump_that_keeps_failing_makes_one_alert(channel, monkeypatch):
    dump = AsyncMock(returncode=1)
    dump.communicate.return_value = (b"-- dump", b"no")
    monkeypatch.setattr(asyncio, "create_subprocess_exec", AsyncMock(return_value=dump))

    async def dumps(returncode: int, times: int) -> None:
        dump.returncode = returncode
        for _ in range(times):
            await dump_database()
            channel.now += HOUR

    await dumps(1, times=5)
    assert channel.about("component") == ["pg_dump"]

    await dumps(0, times=1)
    await dumps(1, times=2)
    assert channel.about("component") == ["pg_dump"] * 2


@pytest.fixture
def loop_that_crashes(channel, monkeypatch):
    """Runs a supervised loop that crashes after each of these times, in seconds."""
    async def run(name: str, *lasts: float) -> None:
        left = list(lasts)

        async def crashes():
            if not left:
                raise asyncio.CancelledError
            channel.now += left.pop(0)
            raise RuntimeError("password=secret at /data")

        monkeypatch.setattr(background_tasks.time, "monotonic", lambda: channel.now)
        monkeypatch.setattr(background_tasks.asyncio, "sleep", AsyncMock())
        with pytest.raises(asyncio.CancelledError):
            await background_tasks.BackgroundTaskManager(engine=None)._supervised(name, crashes)

    return run


async def test_a_loop_that_keeps_crashing_makes_one_alert(channel, loop_that_crashes):
    await loop_that_crashes("scheduler", *[60] * 200)
    assert channel.about("loop") == ["scheduler"]


async def test_a_loop_that_worked_for_a_while_then_crashes_is_another_outage(channel, loop_that_crashes):
    await loop_that_crashes("scheduler", 60, 2 * HOUR, 60)
    assert channel.about("loop") == ["scheduler"] * 2


async def test_two_loops_crashing_together_are_both_announced(channel, loop_that_crashes):
    await loop_that_crashes("scheduler", 1)
    await loop_that_crashes("library_cache", 1)
    assert channel.about("loop") == ["scheduler", "library_cache"]


async def test_a_saturated_pool_makes_one_alert_until_it_has_room_again(channel, monkeypatch):
    connections = [5] * 40 + [0] + [5] * 40  # taken out of five, at each check
    monkeypatch.setattr(background_tasks, "AsyncSession", lambda *_, **__: AsyncMock())

    async def next_check(seconds: float) -> None:
        channel.now += seconds
        if seconds == background_tasks.HEALTH_MONITOR_INTERVAL_SEC:
            connections.pop(0)
        if not connections:
            raise asyncio.CancelledError

    monkeypatch.setattr(background_tasks.asyncio, "sleep", next_check)
    pool = SimpleNamespace(checkedout=lambda: connections[0], size=lambda: 5, overflow=lambda: 0)
    with pytest.raises(asyncio.CancelledError):
        await background_tasks.BackgroundTaskManager(SimpleNamespace(pool=pool))._periodic_health_monitor()

    assert channel.about("checked_out") == ["5", "5"]

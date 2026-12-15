"""The sign of life of MediaKeeper, and the days down it turns into pause days."""
import asyncio
from datetime import UTC, date, datetime, timedelta
from unittest.mock import AsyncMock, patch
from zoneinfo import ZoneInfo

import pytest

from services import background_tasks, heartbeat
from services.background_tasks import BackgroundTaskManager
from services.heartbeat import (
    BEAT_INTERVAL_SECONDS,
    LAST_ALIVE_KEY,
    Heartbeat,
    down_days,
)
from services.instance_time import INSTANCE_TIMEZONE_KEY
from services.portal.streak_pauses import (
    add_detected_pauses,
    add_pause,
    list_pauses,
    load_paused_days,
)
from services.settings import get_setting, set_setting

PARIS = ZoneInfo("Europe/Paris")
TEN_MINUTES = timedelta(minutes=10)


def _at(*parts: int) -> datetime:
    return datetime(*parts, tzinfo=UTC)


@pytest.fixture
def server(db_session, monkeypatch):
    """A server whose two clocks the test sets: the machine's, and the running time."""
    return _Server(db_session, monkeypatch)


class _Server:
    def __init__(self, db, monkeypatch) -> None:
        self._db = db
        self._monkeypatch = monkeypatch
        self._running = 0.0
        self.restart()

    def restart(self) -> None:
        self._monkeypatch.setattr(heartbeat, "_running_seconds", lambda: self._running)
        self._heartbeat = Heartbeat()

    async def beat(self, clock: datetime, *, after: timedelta = timedelta()) -> None:
        """A beat when the machine says ``clock``, really ``after`` the previous one."""
        self._running += after.total_seconds()

        class _Frozen(datetime):
            @classmethod
            def now(cls, tz=None):
                return clock

        self._monkeypatch.setattr(heartbeat, "datetime", _Frozen)
        await self._heartbeat.beat(self._db)
        # What was not committed is gone: the next beat reads what a new session would.
        await self._db.rollback()

    async def pauses(self) -> list[tuple[str, str, str]]:
        return [(pause["start"], pause["end"], pause["origin"]) for pause in await list_pauses(self._db)]


@pytest.mark.parametrize(("since", "until", "expected"), [
    # Six hours to the second, then one second short.
    (_at(2026, 3, 10, 8), _at(2026, 3, 10, 14), [10]),
    (_at(2026, 3, 10, 8, 0, 1), _at(2026, 3, 10, 14), []),
    # The night counts for nothing: down from 20:00 to 08:00, twelve hours, pauses no day.
    (_at(2026, 3, 10, 20), _at(2026, 3, 11, 4), []),
    (_at(2026, 3, 10, 20), _at(2026, 3, 11, 8), []),
    # Six hours in the evening, to which the morning after adds nothing.
    (_at(2026, 3, 10, 18), _at(2026, 3, 11, 6), [10]),
    (_at(2026, 3, 10, 18), _at(2026, 3, 11, 14), [10, 11]),
    # Several days: the first and the last only with their own six hours.
    (_at(2026, 3, 10, 22), _at(2026, 3, 14, 3), [11, 12, 13]),
    (_at(2026, 3, 10, 12), _at(2026, 3, 14, 9), [10, 11, 12, 13]),
])
def test_a_day_counts_as_down_from_six_hours_of_watching_time(since, until, expected):
    assert [day.day for day in down_days(since, until, UTC)] == expected


def test_the_days_down_are_those_of_the_zone():
    # 03:00 to 13:00 in UTC is 04:00 to 14:00 in Paris: six watching hours there, five here.
    gap = (_at(2026, 1, 11, 3), _at(2026, 1, 11, 13))
    assert down_days(*gap, UTC) == []
    assert down_days(*gap, PARIS) == [date(2026, 1, 11)]


def test_the_watching_hours_follow_the_clock_of_the_season():
    # 06:00 to 12:00 in UTC: 08:00 to 14:00 in summer time, 07:00 to 13:00 in winter time.
    assert down_days(_at(2026, 3, 29, 6), _at(2026, 3, 29, 12), PARIS) == [date(2026, 3, 29)]
    assert down_days(_at(2026, 10, 25, 6), _at(2026, 10, 25, 12), PARIS) == []
    # The longest night of the year, down from 23:00 to 08:00 on the clock, pauses no day,
    # and neither do the fourteen real hours of a shutdown from 19:00 to 08:00 across it.
    assert down_days(_at(2026, 10, 24, 21), _at(2026, 10, 25, 7), PARIS) == []
    assert down_days(_at(2026, 10, 24, 17), _at(2026, 10, 25, 7), PARIS) == []


def test_a_local_day_the_calendar_skipped_pauses_nothing():
    """Apia crossed the date line in 2011: nobody missed a 30th of December that never was."""
    days = down_days(_at(2011, 12, 28), _at(2012, 1, 2), ZoneInfo("Pacific/Apia"))
    assert date(2011, 12, 30) not in days
    assert (len(days), days[0], days[-1]) == (6, date(2011, 12, 27), date(2012, 1, 2))


def test_a_gap_longer_than_a_pause_keeps_its_latest_days():
    days = down_days(_at(2020, 1, 1), _at(2026, 3, 10, 23), UTC)
    assert (len(days), days[0], days[-1]) == (366, date(2025, 3, 10), date(2026, 3, 10))


@pytest.mark.asyncio
async def test_the_first_beat_detects_nothing(db_session, server):
    await server.beat(_at(2026, 3, 10, 12))
    assert await get_setting(db_session, LAST_ALIVE_KEY) == "2026-03-10T12:00:00+00:00"
    assert await server.pauses() == []


@pytest.mark.asyncio
async def test_an_outage_becomes_one_pause_in_the_saved_zone(db_session, server):
    await set_setting(db_session, INSTANCE_TIMEZONE_KEY, "Europe/Paris")
    await server.beat(_at(2026, 1, 10, 23))
    server.restart()
    await server.beat(_at(2026, 1, 13, 5))
    await server.beat(_at(2026, 1, 13, 5, 10), after=TEN_MINUTES)

    assert await server.pauses() == [("2026-01-11", "2026-01-12", "auto")]
    assert await get_setting(db_session, LAST_ALIVE_KEY) == "2026-01-13T05:10:00+00:00"


@pytest.mark.asyncio
async def test_a_short_restart_pauses_nothing(server):
    await server.beat(_at(2026, 3, 10, 8))
    server.restart()
    await server.beat(_at(2026, 3, 10, 13, 59, 59))
    assert await server.pauses() == []


@pytest.mark.asyncio
async def test_a_server_switched_off_every_night_pauses_nothing(server):
    """Off at 22:50, on at 09:00, night after night: ten hours down break no streak."""
    for day in range(10, 14):
        await server.beat(_at(2026, 3, day, 22, 50), after=TEN_MINUTES)
        server.restart()
        await server.beat(_at(2026, 3, day + 1, 9))
    assert await server.pauses() == []


@pytest.mark.asyncio
@pytest.mark.parametrize("wrong", [timedelta(days=-3), timedelta(days=2), timedelta(days=-5000)])
async def test_a_clock_wrong_for_a_while_is_no_outage(db_session, server, wrong):
    start = _at(2026, 3, 10, 8)
    await server.beat(start)
    await server.beat(start + TEN_MINUTES + wrong, after=TEN_MINUTES)
    await server.beat(start + 2 * TEN_MINUTES, after=TEN_MINUTES)
    assert await server.pauses() == []
    assert await get_setting(db_session, LAST_ALIVE_KEY) == "2026-03-10T08:20:00+00:00"


@pytest.mark.asyncio
async def test_a_clock_behind_at_boot_waits_and_still_finds_the_outage(server):
    """No battery: the machine starts in 2012, and is set right a few minutes later."""
    await server.beat(_at(2026, 3, 10, 12))
    server.restart()
    await server.beat(_at(2012, 1, 1))
    assert await server.pauses() == []
    await server.beat(_at(2026, 3, 13, 12), after=TEN_MINUTES)
    assert await server.pauses() == [("2026-03-10", "2026-03-12", "auto")]


@pytest.mark.asyncio
async def test_a_last_beat_in_the_future_is_dropped_after_an_hour(db_session, server):
    await set_setting(db_session, LAST_ALIVE_KEY, "2040-01-01T00:00:00+00:00")
    now = _at(2026, 3, 10, 8)
    await server.beat(now)
    await server.beat(now + timedelta(minutes=59), after=timedelta(minutes=59))
    assert await get_setting(db_session, LAST_ALIVE_KEY) == "2040-01-01T00:00:00+00:00"
    await server.beat(now + timedelta(hours=1), after=timedelta(minutes=1))
    assert await get_setting(db_session, LAST_ALIVE_KEY) == "2026-03-10T09:00:00+00:00"
    assert await server.pauses() == []


@pytest.mark.asyncio
async def test_a_database_out_of_reach_is_an_outage(server, monkeypatch):
    """The process runs on, its beats fail: its own running time measures the gap."""
    await server.beat(_at(2026, 3, 10, 8))
    with monkeypatch.context() as patched:
        patched.setattr(heartbeat, "set_setting", AsyncMock(side_effect=RuntimeError("Test error")))
        with pytest.raises(RuntimeError):
            await server.beat(_at(2026, 3, 10, 10), after=timedelta(hours=2))
    await server.beat(_at(2026, 3, 10, 15), after=timedelta(hours=5))
    assert await server.pauses() == [("2026-03-10", "2026-03-10", "auto")]


@pytest.mark.asyncio
async def test_days_already_paused_are_not_paused_twice(db_session, server):
    await add_pause(db_session, date(2026, 3, 11), date(2026, 3, 12))
    await db_session.commit()
    await server.beat(_at(2026, 3, 10, 0))
    server.restart()
    await server.beat(_at(2026, 3, 13, 23))

    assert await server.pauses() == [
        ("2026-03-13", "2026-03-13", "auto"),
        ("2026-03-11", "2026-03-12", "manual"),
        ("2026-03-10", "2026-03-10", "auto"),
    ]
    assert len(await load_paused_days(db_session)) == 4


@pytest.mark.asyncio
async def test_days_before_the_first_one_allowed_leave_the_list_readable(db_session):
    await add_pause(db_session, date(2026, 3, 11), date(2026, 3, 12))
    added = await add_detected_pauses(db_session, [date(1970, 1, 1), date(1999, 12, 31), date(2000, 1, 1)])
    await db_session.commit()
    assert [(pause["start"], pause["end"]) for pause in added] == [("2000-01-01", "2000-01-01")]
    assert await load_paused_days(db_session) == {date(2000, 1, 1), date(2026, 3, 11), date(2026, 3, 12)}


@pytest.mark.asyncio
@pytest.mark.parametrize("raw", ["yesterday", "0001-01-01T00:00:00+14:00"])
async def test_an_unreadable_last_beat_is_replaced(db_session, server, raw):
    await set_setting(db_session, LAST_ALIVE_KEY, raw)
    await server.beat(_at(2026, 3, 10, 12))
    assert await get_setting(db_session, LAST_ALIVE_KEY) == "2026-03-10T12:00:00+00:00"
    assert await server.pauses() == []


def test_the_running_time_never_goes_back():
    first = heartbeat._running_seconds()
    assert heartbeat._running_seconds() >= first


@pytest.mark.asyncio
async def test_the_loop_outlives_a_beat_that_fails_and_one_that_hangs(db_session, monkeypatch):
    beats, waits = [], []

    async def beat(self, _db):
        beats.append(self)
        if len(beats) == 1:
            raise RuntimeError("Test error")
        if len(beats) == 2:
            await asyncio.Event().wait()

    async def sleep(seconds):
        waits.append(seconds)
        if len(beats) == 3:
            raise asyncio.CancelledError

    monkeypatch.setattr(Heartbeat, "beat", beat)
    monkeypatch.setattr(background_tasks, "HEARTBEAT_TIMEOUT_SEC", 0.01)
    with patch.object(background_tasks, "AsyncSession"), patch.object(
        background_tasks.asyncio, "sleep", sleep,
    ), pytest.raises(asyncio.CancelledError):
        await BackgroundTaskManager(AsyncMock())._periodic_heartbeat()
    assert waits == [BEAT_INTERVAL_SECONDS] * 3
    # One process, one running time: the same heartbeat throughout.
    assert len(set(map(id, beats))) == 1


@pytest.mark.asyncio
async def test_the_manager_beats_before_it_asks_emby_anything():
    manager = BackgroundTaskManager(AsyncMock())
    loops, at_emby = {}, []

    def supervised(name, loop):
        loops[name] = loop
        return asyncio.sleep(0)

    async def emby_logs(_session):
        at_emby.extend(loops)

    with patch.object(manager, "_supervised", supervised), patch.object(
        background_tasks, "fetch_and_store_emby_logs", emby_logs,
    ), patch.object(background_tasks, "AsyncSession"):
        await manager.start()
        await manager.stop()
    assert at_emby == ["heartbeat"]
    assert loops["heartbeat"] == manager._periodic_heartbeat
    assert "health_monitor" in loops

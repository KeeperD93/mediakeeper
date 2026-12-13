"""Sign of life of MediaKeeper, and the days it was down, read from the gap between two beats.

A day down long enough during the hours people watch becomes a pause day of the day streaks.
Across a restart only the clock of the machine can tell how long that was. While the process
runs its own running time does, so setting the clock right is no outage, and a database out of
reach is one.
"""
import logging
import time
from datetime import UTC, date, datetime, timedelta, tzinfo
from datetime import time as clock_time

from sqlalchemy.ext.asyncio import AsyncSession

from constants.streak_pauses import MAX_PAUSE_DAYS
from services.instance_time import get_instance_zone, to_local
from services.portal.streak_pauses import add_detected_pauses
from services.settings import get_setting, set_setting

logger = logging.getLogger("mediakeeper.heartbeat")

LAST_ALIVE_KEY = "system.last_alive_at"
BEAT_INTERVAL_SECONDS = 600
MIN_DOWNTIME = timedelta(hours=6)
# How long a clock behind the last beat is given to be set right, as after a boot offline.
CLOCK_GRACE_SECONDS = 3600
# When watching starts. An outage over before it stopped nobody, and counting the night would
# pause every day of a server switched off each night: no streak could ever break again.
WATCH_DAY_START = clock_time(8)
_ONE_DAY = timedelta(days=1)


def _running_seconds() -> float:
    """Elapsed time no clock change moves. On Linux it also counts the time spent suspended."""
    if hasattr(time, "CLOCK_BOOTTIME"):
        return time.clock_gettime(time.CLOCK_BOOTTIME)
    return time.monotonic()


def _watching_hours(day: date, zone: tzinfo) -> tuple[datetime, datetime]:
    """The hours of ``day`` in ``zone`` when someone could have watched, as UTC instants.

    Kept in UTC because subtracting two datetimes of the same zone takes their wall clocks:
    the hours a day really lasted would be lost, and a day the calendar skipped would look whole.
    """
    return (
        datetime.combine(day, WATCH_DAY_START, tzinfo=zone).astimezone(UTC),
        datetime.combine(day + _ONE_DAY, clock_time.min, tzinfo=zone).astimezone(UTC),
    )


def down_days(since: datetime, until: datetime, zone: tzinfo) -> list[date]:
    """The days of ``zone`` whose watching hours hold at least ``MIN_DOWNTIME`` of the gap between
    two UTC times, the latest ones only when it is longer than a pause can be."""
    last_day = to_local(until, zone).date()
    day = max(to_local(since, zone).date(), last_day - timedelta(days=MAX_PAUSE_DAYS - 1))
    days = []
    while day <= last_day:
        opens, closes = _watching_hours(day, zone)
        if min(until, closes) - max(since, opens) >= MIN_DOWNTIME:
            days.append(day)
        day += _ONE_DAY
    return days


async def _last_beat(db: AsyncSession) -> datetime | None:
    raw = await get_setting(db, LAST_ALIVE_KEY)
    if not raw:
        return None
    try:
        return datetime.fromisoformat(raw).astimezone(UTC)
    except (ValueError, OverflowError) as exc:
        # Raising would keep the next beat from ever replacing the value.
        logger.warning("[HEARTBEAT] last beat unreadable, no downtime looked for: %s", exc)
        return None


class Heartbeat:
    """The beats of one process."""

    def __init__(self) -> None:
        self._started = _running_seconds()
        self._recorded: float | None = None

    async def beat(self, db: AsyncSession) -> None:
        """Pause the days MediaKeeper was down since the last beat, then record this one."""
        now, running = datetime.now(UTC), _running_seconds()
        if self._recorded is not None:
            since = now - timedelta(seconds=running - self._recorded)
        else:
            since = await _last_beat(db)
            if since is not None and now < since and running - self._started < CLOCK_GRACE_SECONDS:
                logger.warning("[HEARTBEAT] clock behind the last beat (%s), waiting for it", since)
                return
        if since is not None and now - since >= MIN_DOWNTIME:
            days = down_days(since, now, await get_instance_zone(db))
            for pause in await add_detected_pauses(db, days):
                logger.info("[HEARTBEAT] down since %s: streaks paused from %s to %s", since, pause["start"], pause["end"])
        await set_setting(db, LAST_ALIVE_KEY, now.isoformat())
        self._recorded = running

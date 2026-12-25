"""Which plays are of a year, and which years a member has something to look back on."""
from collections import Counter
from collections.abc import Sequence
from datetime import UTC, datetime, tzinfo
from typing import Final

from sqlalchemy import ColumnElement, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.playback_stats import PlaybackSession
from services.instance_time import to_local

# Older than any media server: an import can bring the year 1, or 1970, for a date nobody kept.
EARLIEST_YEAR: Final[int] = 2000
# Under a minute, the page would have nothing but zeros to show.
MIN_WATCHED_SECONDS: Final[int] = 60
# The month a year is looked back on: it opens on the one just ended.
_LOOKING_BACK: Final[int] = 1


def year_bounds(year: int, zone: tzinfo) -> tuple[datetime, datetime]:
    """Its first moment and that of the next one, on the clock of ``zone``. In UTC: SQLite would
    drop any other offset."""
    return datetime(year, 1, 1, tzinfo=zone).astimezone(UTC), datetime(year + 1, 1, 1, tzinfo=zone).astimezone(UTC)


def started_in(year: int, zone: tzinfo) -> tuple[ColumnElement[bool], ColumnElement[bool]]:
    """A play is of the year it started in, whole, as the profile page counts it in a day and a
    month: one that runs past New Year's Eve is neither cut nor counted twice."""
    start, end = year_bounds(year, zone)
    return PlaybackSession.started_at >= start, PlaybackSession.started_at < end


async def years_watched(
    db: AsyncSession, played: Sequence[ColumnElement[bool]], now: datetime, zone: tzinfo,
) -> list[int]:
    """The years holding something of what ``played`` keeps, latest first. One to come is nobody's:
    the clock of a server was once ahead."""
    rows = await db.execute(
        select(PlaybackSession.started_at, PlaybackSession.exclusive_seconds)
        .where(*played, PlaybackSession.exclusive_seconds > 0)
    )
    seconds: Counter[int] = Counter()
    for started_at, watched in rows:
        if local := to_local(started_at, zone):
            seconds[local.year] += watched
    return sorted(
        (year for year, total in seconds.items() if EARLIEST_YEAR <= year <= now.year and total >= MIN_WATCHED_SECONDS),
        reverse=True,
    )


def year_to_open(years: Sequence[int], now: datetime) -> int:
    """The latest of ``years``, or in January the one that has just ended."""
    just_ended = now.year - 1
    return just_ended if now.month == _LOOKING_BACK and just_ended in years else years[0]

"""Which plays are of a year, and which years a member has something to look back on."""
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime, tzinfo
from typing import Final

from sqlalchemy import ColumnElement, and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.playback_stats import PlaybackSession
from models.portal.profile import UserProfile
from models.user import User
from services.instance_time import to_local
from services.portal.exclusions import get_exclusion_filters
from services.portal.playback_owner import played_by

# Older than any media server: an import can bring the year 1, or 1970, for a date nobody kept.
EARLIEST_YEAR: Final[int] = 2000
# Under a minute, the page would have nothing but zeros to show.
MIN_WATCHED_SECONDS: Final[int] = 60
# The month a year is looked back on: it is announced then, and the page opens on it.
LOOKING_BACK_MONTH: Final[int] = 1


def year_bounds(year: int, zone: tzinfo) -> tuple[datetime, datetime]:
    """Its first moment and that of the next one, on the clock of ``zone``. In UTC: SQLite would
    drop any other offset."""
    return datetime(year, 1, 1, tzinfo=zone).astimezone(UTC), datetime(year + 1, 1, 1, tzinfo=zone).astimezone(UTC)


def started_in(year: int, zone: tzinfo) -> tuple[ColumnElement[bool], ColumnElement[bool]]:
    """A play is of the year it started in, whole, as the profile page counts it in a day and a
    month: one that runs past New Year's Eve is neither cut nor counted twice."""
    start, end = year_bounds(year, zone)
    return PlaybackSession.started_at >= start, PlaybackSession.started_at < end


@dataclass(frozen=True)
class Asked:
    """One year of one member: whose plays, and without which."""

    user_id: int
    year: int
    now: datetime
    zone: tzinfo
    theirs: ColumnElement[bool]
    excluded: Sequence[ColumnElement[bool]]

    def of(self, year: int) -> "Asked":
        return replace(self, year=year)

    @property
    def in_progress(self) -> bool:
        return self.year == self.now.year

    @property
    def start(self) -> datetime:
        return year_bounds(self.year, self.zone)[0]

    @property
    def end(self) -> datetime:
        return year_bounds(self.year, self.zone)[1]

    @property
    def plays(self) -> ColumnElement[bool]:
        """Theirs of that year. The titles the admin left out are still among them."""
        return and_(self.theirs, *started_in(self.year, self.zone))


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


async def members_who_watched(db: AsyncSession, year: int, zone: tzinfo) -> set[int]:
    """Whoever has something to look back on in ``year``, as ``years_watched`` tells it of one
    member: in one query, the plays of each account of the media server added up first."""
    watched = (
        select(
            PlaybackSession.user_id, PlaybackSession.user_name,
            func.sum(PlaybackSession.exclusive_seconds).label("seconds"),
        )
        .where(*started_in(year, zone), *await get_exclusion_filters(db))
        .group_by(PlaybackSession.user_id, PlaybackSession.user_name)
        .subquery("watched")
    )
    members = await db.scalars(
        select(UserProfile.user_id)
        .join(User, User.id == UserProfile.user_id)
        .join(watched, played_by(watched.c, UserProfile.emby_user_id, User.username))
        # An empty id links nobody, which ``played_by`` cannot tell of a column.
        .where(or_(watched.c.user_id != "", UserProfile.emby_user_id.is_(None), UserProfile.emby_user_id != ""))
        .group_by(UserProfile.user_id)
        .having(func.sum(watched.c.seconds) >= MIN_WATCHED_SECONDS)
    )
    return set(members)


def year_to_open(years: Sequence[int], now: datetime) -> int:
    """The latest of ``years``, or in January the one that has just ended."""
    just_ended = now.year - 1
    return just_ended if now.month == LOOKING_BACK_MONTH and just_ended in years else years[0]

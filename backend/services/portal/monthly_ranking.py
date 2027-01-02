"""Final ranking of every finished month, rebuilt from the XP ledger.

Nothing is stored: a past month always follows the current rules, the current
exclusions and the current time zone, like the live leaderboard it must agree with.
"""
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, tzinfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.portal.xp_ledger import XpLedger
from services.instance_time import get_instance_zone, to_local
from services.portal._leaderboard_helpers import (
    activity_xp_by_user_and_period,
    excluded_from_leaderboard,
)
from services.portal.xp import ACTIVITY_XP_ACTIONS

# A month played alone is no competition, even though its ranking still exists.
COMPETITOR_MIN_PLAYERS = 2
# No media server kept plays by then. The year 1 of a play brought in without a date would make thousands of months.
_NO_PLAY_BEFORE = datetime(2000, 1, 1, tzinfo=UTC)


@dataclass(frozen=True)
class MonthlyEntry:
    user_id: int
    xp: int
    rank: int


def _ranked(xp_by_user: dict[int, int]) -> list[MonthlyEntry]:
    """Best first; equal totals share a rank (1, 1, 3) and follow ``user_id``."""
    entries: list[MonthlyEntry] = []
    ordered = sorted(xp_by_user.items(), key=lambda item: (-item[1], item[0]))
    for position, (user_id, xp) in enumerate(ordered, start=1):
        rank = entries[-1].rank if entries and entries[-1].xp == xp else position
        entries.append(MonthlyEntry(user_id, xp, rank))
    return entries


def contested_ranks(
    rankings: dict[tuple[int, int], list[MonthlyEntry]],
) -> dict[int, list[tuple[tuple[int, int], int]]]:
    """``{user_id: [(month, rank)]}`` over the months that make a competition, oldest first."""
    ranks: dict[int, list[tuple[tuple[int, int], int]]] = defaultdict(list)
    for month in sorted(rankings):
        if len(rankings[month]) >= COMPETITOR_MIN_PLAYERS:
            for entry in rankings[month]:
                ranks[entry.user_id].append((month, entry.rank))
    return ranks


def podiums_of(
    user_id: int, rankings: dict[tuple[int, int], list[MonthlyEntry]],
) -> list[tuple[tuple[int, int], int | None]]:
    """``[(month, rank)]`` over the months that make a competition, oldest first: ``None`` in one
    this player earned nothing in."""
    own = dict(contested_ranks(rankings).get(user_id, []))
    return [
        (month, own.get(month)) for month in sorted(rankings) if len(rankings[month]) >= COMPETITOR_MIN_PLAYERS
    ]


async def finished_month_rankings(
    db: AsyncSession,
) -> dict[tuple[int, int], list[MonthlyEntry]]:
    """Return ``{(year, month): entries}`` for every month before the current one.

    Months are cut on the calendar of the instance, here like on the live leaderboard:
    a SQL ``extract()`` would follow the time zone of the PostgreSQL session.
    """
    first = await db.scalar(
        select(XpLedger.created_at)
        .where(XpLedger.action.in_(ACTIVITY_XP_ACTIONS), XpLedger.created_at >= _NO_PLAY_BEFORE)
        .order_by(XpLedger.created_at).limit(1)
    )
    if first is None:
        return {}
    zone = await get_instance_zone(db)
    return await rankings_over(db, finished_months(to_local(first, zone), datetime.now(UTC)), zone)


def finished_months(start: datetime, now: datetime) -> list[tuple[datetime, datetime]]:
    """Where each month starts and ends (UTC), from that of ``start`` to the last one that is over, on the clock of ``start``."""
    months: list[tuple[datetime, datetime]] = []
    begins = start.replace(day=1, hour=0, minute=0, second=0, microsecond=0, fold=0)
    while (ends := (begins + timedelta(days=32)).replace(day=1)) <= now:
        months.append((begins.astimezone(UTC), ends.astimezone(UTC)))
        begins = ends
    return months


async def rankings_over(
    db: AsyncSession, months: list[tuple[datetime, datetime]], zone: tzinfo,
) -> dict[tuple[int, int], list[MonthlyEntry]]:
    """The ranking of each of these months. The database adds the XP up: read row by row, that of a
    whole instance holds back whoever waits for it."""
    earned = await activity_xp_by_user_and_period(db, await excluded_from_leaderboard(db), months) if months else []
    return rank_months(((row.user_id, months[row.period][0], row.total_xp) for row in earned), zone)


async def ranking_rows(db: AsyncSession, before: datetime, excluded_ids: list[int]) -> list:
    """The ledger rows a month ranking adds up, ``(id, user_id, created_at, xp)``: the
    activity earned before ``before`` (UTC) by the players it may show."""
    stmt = select(XpLedger.id, XpLedger.user_id, XpLedger.created_at, XpLedger.xp).where(
        XpLedger.action.in_(ACTIVITY_XP_ACTIONS),
        XpLedger.created_at < before,
    )
    if excluded_ids:
        stmt = stmt.where(~XpLedger.user_id.in_(excluded_ids))
    return (await db.execute(stmt)).all()


def rank_months(
    earned: Iterable[tuple[int, datetime, int]], zone: tzinfo,
) -> dict[tuple[int, int], list[MonthlyEntry]]:
    """Ranking of each month of ``zone`` from ``(user_id, created_at, xp)`` rows."""
    totals: dict[tuple[int, int], dict[int, int]] = defaultdict(lambda: defaultdict(int))
    for user_id, created_at, xp in earned:
        moment = to_local(created_at, zone)
        totals[(moment.year, moment.month)][user_id] += xp
    return {month: _ranked(xp_by_user) for month, xp_by_user in totals.items()}


async def month_rankings(
    db: AsyncSession, zone: tzinfo, before: datetime,
) -> dict[tuple[int, int], list[MonthlyEntry]]:
    """Ranking of each month of ``zone`` from the activity earned before ``before`` (UTC)."""
    rows = await ranking_rows(db, before, await excluded_from_leaderboard(db))
    return rank_months(((row.user_id, row.created_at, row.xp) for row in rows), zone)

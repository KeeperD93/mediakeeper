"""Final ranking of every finished month, rebuilt from the XP ledger.

Nothing is stored: a past month always follows the current rules, the current
exclusions and the current time zone, like the live leaderboard it must agree with.
"""
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, tzinfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.leaderboard import LeaderboardPeriod
from models.portal.xp_ledger import XpLedger
from services.instance_time import get_instance_zone, to_local
from services.portal._leaderboard_helpers import excluded_from_leaderboard
from services.portal._leaderboard_periods import period_bounds
from services.portal.xp import ACTIVITY_XP_ACTIONS

# A month played alone is no competition, even though its ranking still exists.
COMPETITOR_MIN_PLAYERS = 2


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
    zone = await get_instance_zone(db)
    month_start = period_bounds(LeaderboardPeriod.MONTH, to_local(datetime.now(UTC), zone)).start
    return await month_rankings(db, zone, month_start)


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

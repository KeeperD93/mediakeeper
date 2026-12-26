"""What every player of a correction run shares: the clocks, the months, the admin's gifts,
the pause days.

Read once per run and free of ORM objects, so it outlives the read-only transaction it
comes from and serves each per-player transaction of an apply, which reads that player's
gifts again just before planning them.
"""
from dataclasses import dataclass
from datetime import UTC, date, datetime, tzinfo

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.leaderboard import LeaderboardPeriod
from constants.zone_correction import (
    MONTH_TURNING,
    ZONE_NOT_CHOSEN,
    ZONE_SAVED_AT_UNKNOWN,
)
from core.datetimes import to_utc
from core.errors import CodedError
from models.portal.achievement import Achievement
from models.portal.audit import AdminAuditLog
from services.instance_time import get_instance_zone, to_local, zone_is_chosen
from services.portal._leaderboard_periods import period_bounds
from services.portal.achievements_required import load_lacking, load_ranked_players
from services.portal.admin_users_constants import (
    ACTION_DEBUG_ACHIEVEMENT_LOCKED,
    ACTION_DEBUG_ACHIEVEMENT_RESET_ALL,
    ACTION_DEBUG_ACHIEVEMENT_UNLOCKED,
    ACTION_SYSTEM_TIMEZONE_CHANGED,
)
from services.portal.monthly_ranking import (
    COMPETITOR_MIN_PLAYERS,
    MonthlyEntry,
    month_rankings,
)
from services.portal.streak_pauses import load_paused_days

type Month = tuple[int, int]


class ZoneCorrectionRefused(CodedError):
    """The run cannot go on; ``code`` tells the client why."""


@dataclass(frozen=True)
class AchievementInfo:
    id: str
    condition_type: str
    threshold: int
    name_key: str


@dataclass(frozen=True)
class Side:
    """One clock the rules are judged on: UTC, or the saved zone."""

    zone: tzinfo
    rankings: dict[Month, list[MonthlyEntry]]


@dataclass(frozen=True)
class Context:
    zone: tzinfo
    zone_saved_at: datetime
    achievements: dict[str, AchievementInfo]
    # Whom the ranking can show: what the Masters ask a player for depends on the others.
    ranked: frozenset[int]
    # And on what the installation has nothing of.
    lacking: frozenset[str]
    utc: Side
    local: Side
    admin_gifts: frozenset[tuple[int, str]]
    competitor_months: dict[str, int]
    paused: frozenset[date]

    @property
    def zone_name(self) -> str:
        return getattr(self.zone, "key", "UTC")


async def _zone_changes(db: AsyncSession) -> list[tuple[datetime | None, str | None, str | None]]:
    """When the zone changed, the one it left and the one it went to, oldest first."""
    rows = await db.execute(
        select(AdminAuditLog.created_at, AdminAuditLog.payload)
        .where(AdminAuditLog.action == ACTION_SYSTEM_TIMEZONE_CHANGED)
        .order_by(AdminAuditLog.id)
    )
    return [(to_utc(created_at), (payload or {}).get("from"), (payload or {}).get("to")) for created_at, payload in rows]


async def load_zone_saved_at(db: AsyncSession) -> datetime | None:
    """When the first zone was saved: the end of the UTC period."""
    return next((moment for moment, left, _ in await _zone_changes(db) if left is None), None)


async def load_zones_left(db: AsyncSession, zone: str | None, now: datetime) -> tuple[tuple[datetime, str], ...]:
    """The zones the instance was in, down to ``zone`` it is in ``now``, each with the moment it was left or, for that
    one, asked about: oldest first. A restored backup brings one the journal never hears of. The next change then
    leaves another than the last it told of: both are given, as nothing says when one followed the other."""
    left, told = [], None
    for moment, former, chosen in [*await _zone_changes(db), (now, zone, None)]:
        left += [(moment, one) for one in dict.fromkeys((told, former)) if moment and one]
        told = chosen
    return tuple(left)


async def load_admin_gifts(db: AsyncSession, user_id: int | None = None) -> frozenset[tuple[int, str]]:
    """``(user_id, achievement_id)`` whose last admin event is a hand unlock, for one player
    when ``user_id`` is given."""
    stmt = (
        select(AdminAuditLog.action, AdminAuditLog.target_user_id, AdminAuditLog.payload)
        .where(AdminAuditLog.action.in_((
            ACTION_DEBUG_ACHIEVEMENT_UNLOCKED,
            ACTION_DEBUG_ACHIEVEMENT_LOCKED,
            ACTION_DEBUG_ACHIEVEMENT_RESET_ALL,
        )))
        .order_by(AdminAuditLog.id)
    )
    if user_id is not None:
        stmt = stmt.where(or_(
            AdminAuditLog.target_user_id == user_id,
            AdminAuditLog.action == ACTION_DEBUG_ACHIEVEMENT_RESET_ALL,
        ))
    rows = (await db.execute(stmt)).all()
    gifts: set[tuple[int, str]] = set()
    for action, target, payload in rows:
        achievement_id = (payload or {}).get("achievement_id")
        if action == ACTION_DEBUG_ACHIEVEMENT_RESET_ALL:
            gifts = {gift for gift in gifts if gift[1] != achievement_id}
        elif action == ACTION_DEBUG_ACHIEVEMENT_UNLOCKED:
            gifts.add((target, achievement_id))
        else:
            gifts.discard((target, achievement_id))
    return frozenset(gifts)


def _contested(rankings: dict) -> dict[Month, tuple[tuple[int, int], ...]]:
    """The months Competitor and The King count, each as its ``(user_id, rank)`` pairs."""
    return {
        month: tuple((entry.user_id, entry.rank) for entry in entries)
        for month, entries in rankings.items()
        if len(entries) >= COMPETITOR_MIN_PLAYERS
    }


def _month_differences(utc: dict[Month, object], local: dict[Month, object]) -> dict[str, int]:
    """Months whose outcome differs between the clocks, and those only the zone has."""
    return {
        "changed": sum(utc.get(month) != local.get(month) for month in utc.keys() | local.keys()),
        "created": len(local.keys() - utc.keys()),
    }


async def build_context(db: AsyncSession) -> Context:
    zone = await get_instance_zone(db)
    if not zone_is_chosen(zone):
        raise ZoneCorrectionRefused(ZONE_NOT_CHOSEN)
    zone_saved_at = await load_zone_saved_at(db)
    if zone_saved_at is None:
        raise ZoneCorrectionRefused(ZONE_SAVED_AT_UNKNOWN)

    # Each clock ranks the months it has finished, as the pass on it does. Until both are
    # in the same month, one of them has a month more to rank.
    now = datetime.now(UTC)
    local_now = to_local(now, zone)
    if (local_now.year, local_now.month) != (now.year, now.month):
        raise ZoneCorrectionRefused(MONTH_TURNING)
    in_utc = await month_rankings(db, UTC, period_bounds(LeaderboardPeriod.MONTH, now).start)
    in_zone = await month_rankings(db, zone, period_bounds(LeaderboardPeriod.MONTH, local_now).start)

    achievements = {
        ach.id: AchievementInfo(ach.id, ach.condition_type, ach.threshold, ach.name_key)
        for ach in (await db.execute(select(Achievement))).scalars()
    }
    return Context(
        zone=zone,
        zone_saved_at=zone_saved_at,
        achievements=achievements,
        ranked=await load_ranked_players(db),
        lacking=await load_lacking(db),
        utc=Side(UTC, in_utc),
        local=Side(zone, in_zone),
        admin_gifts=await load_admin_gifts(db),
        competitor_months=_month_differences(_contested(in_utc), _contested(in_zone)),
        paused=await load_paused_days(db),
    )

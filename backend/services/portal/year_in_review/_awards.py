"""What a member won in a year: trophies, levels, and their best place in a month."""
from datetime import UTC, datetime, tzinfo
from typing import Final

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.datetimes import to_utc
from models.portal.achievement import Achievement, UserAchievement
from services.portal._leaderboard_helpers import (
    activity_xp_by_user_and_period,
    excluded_from_leaderboard,
)
from services.portal.achievements_rarity import rarity_name
from services.portal.monthly_ranking import MonthlyEntry, podiums_of, rank_months
from services.portal.trophy_rules import RULES, load_player

type Rankings = dict[tuple[int, int], list[MonthlyEntry]]

_LEVEL: Final[str] = "profile_level"
# Trophies shown by name, the hardest first: the others are only counted.
_TROPHIES_NAMED: Final[int] = 6


async def trophies_won(db: AsyncSession, user_id: int, start: datetime, end: datetime) -> dict:
    """Those won between the two moments. One without a date is of no year."""
    won = (await db.execute(
        select(Achievement.id, Achievement.name_key, Achievement.icon, Achievement.tier, Achievement.next_tier_id)
        .join(UserAchievement, UserAchievement.achievement_id == Achievement.id)
        .where(
            UserAchievement.user_id == user_id, UserAchievement.unlocked.is_(True),
            UserAchievement.unlocked_at >= start, UserAchievement.unlocked_at < end,
        )
        .order_by(Achievement.tier.desc(), UserAchievement.unlocked_at, Achievement.id)
    )).all()
    ids = {trophy.id for trophy in won}
    # The tiers of a trophy share its name: the last one won speaks for them.
    named = [trophy for trophy in won if trophy.next_tier_id not in ids][:_TROPHIES_NAMED]
    return {
        "count": len(won),
        "hardest": [
            {
                "id": trophy.id, "name_key": trophy.name_key, "icon": trophy.icon, "rarity": rarity_name(trophy.tier),
            } for trophy in named
        ],
    }


async def levels_gained(db: AsyncSession, user_id: int, start: datetime, end: datetime) -> dict | None:
    """How many levels were gained between the two moments, and the one held at the end. ``None``
    when the XP kept does not say when each was reached: a level is then of no certain year."""
    player = await load_player(db, user_id, [_LEVEL], dated=True)
    progress = RULES[_LEVEL].read(player) if player else None
    # The first level is where everybody starts: it has no date.
    reached = progress.steps[1:] if progress else ()
    dated = [at for moment in reached if (at := to_utc(moment))]
    if len(dated) < len(reached):
        return None
    return {"gained": sum(start <= at < end for at in dated), "reached": 1 + sum(at < end for at in dated)}


async def year_rankings(db: AsyncSession, year: int, now: datetime, zone: tzinfo) -> Rankings:
    """The ranking of each finished month of ``year``, as ``finished_month_rankings`` gives it: the
    database adds the XP up, a year of a whole instance being too much to read row by row."""
    firsts = [datetime(year + month // 12, month % 12 + 1, 1, tzinfo=zone).astimezone(UTC) for month in range(13)]
    months = [(first, end) for first, end in zip(firsts, firsts[1:], strict=False) if end <= now]
    earned = await activity_xp_by_user_and_period(db, await excluded_from_leaderboard(db), months) if months else []
    return rank_months(((row.user_id, months[row.period][0], row.total_xp) for row in earned), zone)


def best_rank(user_id: int, rankings: Rankings) -> dict | None:
    """Their best place, in the first month they held it. A month played alone is no contest."""
    held = [(rank, month) for month, rank in podiums_of(user_id, rankings) if rank is not None]
    if not held:
        return None
    rank, (year, month) = min(held)
    return {"rank": rank, "month": f"{year}-{month:02}"}

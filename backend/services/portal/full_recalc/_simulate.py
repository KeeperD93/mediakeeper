"""What the admin decides on: the plan of a recalculation, told member by member, and nothing written."""
import asyncio
from collections import Counter
from collections.abc import Collection, Mapping
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.full_recalc import Step
from models.portal.achievement import UserAchievement
from models.portal.profile import UserProfile
from models.user import User
from services.portal._display_name import resolve_display_name

from ._apart import plan_apart
from ._apply import Told
from ._outcome import PlayerPlan
from ._plan import Plan


async def simulate_full_recalc(db: AsyncSession, *, as_of: datetime, told: Told = lambda step, done, total: None) -> dict:
    told(Step.PLANNING, 0, 0)
    plan = await plan_apart(as_of, progress=lambda done, total: told(Step.PLANNING, done, total))
    rows = await db.execute(select(User.id, User.username, UserProfile.display_name).join(UserProfile, UserProfile.user_id == User.id))
    people = {row.id: {"username": row.username, "display_name": resolve_display_name(row.display_name or row.username, row.id)} for row in rows}
    holders = await db.execute(
        select(UserAchievement.achievement_id, func.count()).where(
            UserAchievement.unlocked.is_(True), UserAchievement.user_id.in_([player.user_id for player in plan.players]),
        ).group_by(UserAchievement.achievement_id)
    )
    # Long enough, with hundreds of members, to keep a page waiting.
    return await asyncio.to_thread(_told, plan, people, dict(holders.all()))


def _told(plan: Plan, people: Mapping[int, dict], holders: Mapping[str, int]) -> dict:
    taken = Counter(one.achievement_id for player in plan.players for one in player.taken)
    moves = [player.level_after - player.level for player in plan.players]
    return {
        "as_of": plan.as_of.isoformat(),
        "plan": plan.fingerprint,
        "players": len(plan.players),
        "players_changed": sum(not player.is_empty for player in plan.players),
        **{kind: sum(len(getattr(player, kind)) for player in plan.players) for kind in ("given", "redated", "taken", "kept", "not_reviewed")},
        "xp_before": sum(player.xp for player in plan.players),
        "xp_after": sum(player.xp_after for player in plan.players),
        "levels_up": sum(move > 0 for move in moves),
        "levels_down": sum(move < 0 for move in moves),
        # A rule that takes a trophy from nearly everybody who holds it deserves a look.
        "taken_from": [{"achievement_id": trophy_id, "members": count, "holders": holders.get(trophy_id, count)} for trophy_id, count in taken.most_common()],
        # Nothing is written for them, and they wait for the next one.
        "broken": [{"user_id": user_id, **people.get(user_id, {})} for user_id in plan.failed],
        "rows": [{"user_id": player.user_id, **people.get(player.user_id, {}), **_row(player)} for player in _worth_telling(plan.players)],
    }


def _worth_telling(players: Collection[PlayerPlan]) -> list[PlayerPlan]:
    return [player for player in players if not player.is_empty or player.kept or player.not_reviewed or player.lower]


def _iso(moment: datetime | None) -> str | None:
    return moment.isoformat() if moment else None


def _row(player: PlayerPlan) -> dict:
    return {
        "xp": player.xp, "xp_after": player.xp_after, "level": player.level, "level_after": player.level_after,
        "given": [{"achievement_id": one.achievement_id, "at": _iso(one.at)} for one in player.given],
        "redated": [{"achievement_id": one.achievement_id, "was": _iso(one.was), "at": _iso(one.at)} for one in player.redated],
        "taken": [{"achievement_id": one.achievement_id, "found": one.found, "asked": one.asked, "reason": one.reason} for one in player.taken],
        "kept": [{"achievement_id": one.achievement_id, "reason": one.reason} for one in player.kept],
        "not_reviewed": list(player.not_reviewed),
        # The progress shown so far, that goes down with the next check.
        "lower": [{"achievement_id": trophy_id, "shown": shown, "found": found} for trophy_id, (shown, found) in sorted(player.lower.items())],
        "takes_off": sorted(player.decorations),
        "series_to_find": len(player.series_to_find),
    }

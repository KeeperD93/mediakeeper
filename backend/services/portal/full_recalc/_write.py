"""Writes what was planned for a member, in a transaction that whoever calls commits for everybody at once.

What moves meanwhile is what a member gains, or wears: their XP moves by what goes and what comes, and what they had
is read from the database, row held, before it is replaced.
"""
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from core.datetimes import to_utc
from models.portal.achievement import UserAchievement
from models.portal.full_recalc_undo import FullRecalcUndo
from models.portal.profile import UserProfile
from services.portal.profile_decorations import (
    stale_decoration_updates,
    unlocked_achievement_ids,
)
from services.portal.xp import (
    ACHIEVEMENT_XP_ACTION,
    MIN_LEVEL,
    achievement_xp_reference,
    floor_adjustment,
    level_from_xp,
    locked_profile,
)

from ._journal import Asked, note_player
from ._ledger import Row, add_rows, as_row, remove_rows
from ._outcome import PlayerPlan

# Names the recalculation in the reference of the rows it leaves behind.
FULL_RECALC_ORIGIN = "full_recalc"

# What a trophy is for a member.
type State = dict[str, Any]
_STATE = (
    UserAchievement.unlocked, UserAchievement.unlocked_at, UserAchievement.progress, UserAchievement.notified, UserAchievement.window_due,
)


class PlanOutdated(Exception):
    """A trophy is no longer as the plan found it."""


@dataclass(frozen=True)
class Held:
    """The line of a trophy, held until the commit."""

    id: int
    state: State


async def hold_trophies(db: AsyncSession, user_id: int, trophies: Collection[str]) -> dict[str, Held]:
    """Before the profile, and in the order the checks take them one by one (``notify_unlocks``), instead of deadlocking."""
    if not trophies:
        return {}
    rows = await db.execute(
        select(UserAchievement.id, UserAchievement.achievement_id, *_STATE)
        .where(UserAchievement.user_id == user_id, UserAchievement.achievement_id.in_(trophies))
        .order_by(UserAchievement.id).with_for_update()
    )
    return {
        row.achievement_id: Held(row.id, {
            "unlocked": bool(row.unlocked), "unlocked_at": to_utc(row.unlocked_at), "progress": row.progress,
            "notified": bool(row.notified), "window_due": bool(row.window_due),
        }) for row in rows
    }


async def write_states(db: AsyncSession, user_id: int, held: Mapping[str, Held], states: Mapping[str, State]) -> None:
    changed = [{"id": held[trophy_id].id, **state} for trophy_id, state in states.items() if trophy_id in held]
    new = [{"user_id": user_id, "achievement_id": trophy_id, **state} for trophy_id, state in states.items() if trophy_id not in held]
    if changed:
        await db.execute(update(UserAchievement), changed)
    if new:
        await db.execute(insert(UserAchievement), new)


def told(state: State) -> dict:
    """For the copy."""
    return {**state, "unlocked_at": state["unlocked_at"] and state["unlocked_at"].isoformat()}


def _states_after(plan: PlayerPlan, held: Mapping[str, Held]) -> dict[str, State]:
    """Nothing is to be said of any: neither by the bell, nor by the window that waits for its member. One that goes
    is announced like any other the day it is won again."""
    after = {}
    for one in plan.given:
        if one.achievement_id in held and held[one.achievement_id].state["unlocked"]:
            raise PlanOutdated(one.achievement_id)
        after[one.achievement_id] = {"unlocked": True, "unlocked_at": one.at, "progress": one.progress, "notified": True, "window_due": False}
    for one in (*plan.redated, *plan.taken):
        if one.achievement_id not in held or not held[one.achievement_id].state["unlocked"]:
            raise PlanOutdated(one.achievement_id)
    for one in plan.redated:
        state = held[one.achievement_id].state
        if state["unlocked_at"] != one.was:
            raise PlanOutdated(one.achievement_id)
        after[one.achievement_id] = {**state, "unlocked_at": one.at}
    for one in plan.taken:
        after[one.achievement_id] = {"unlocked": False, "unlocked_at": None, "progress": one.progress, "notified": False, "window_due": False}
    return after


def _rows_to_add(plan: PlayerPlan, as_of: datetime, removed: Collection[Row]) -> list[dict]:
    """A trophy nobody knows the day of is paid on that of the recalculation."""
    paid = {row.reference: row.xp for row in removed if row.action == ACHIEVEMENT_XP_ACTION}
    trophies = [(one.achievement_id, one.xp, one.at) for one in plan.given if one.xp]
    trophies += [
        (one.achievement_id, xp + one.xp_moves, one.at) for one in plan.redated
        if (xp := paid.get(achievement_xp_reference(one.achievement_id))) is not None
    ]
    return [
        *({"action": row.action, "reference": row.reference, "xp": row.xp, "created_at": row.at} for row in (plan.watch.inserted if plan.watch else ())),
        *(
            {"action": ACHIEVEMENT_XP_ACTION, "reference": achievement_xp_reference(trophy_id), "xp": xp, "created_at": at or as_of}
            for trophy_id, xp, at in trophies
        ),
    ]


async def move_xp(db: AsyncSession, profile: UserProfile, removed: Collection[Row], added: list[Row], origin: str) -> dict:
    """What went and what came, on top of what they have now. The row a floor asks for joins ``added``."""
    before, level = profile.xp or 0, profile.level or MIN_LEVEL
    moved = sum(row.xp for row in added) - sum(row.xp for row in removed)
    profile.xp = max(0, before + moved)
    profile.level = level_from_xp(profile.xp)
    if row := floor_adjustment(profile.user_id, xp_before=before, xp_after=profile.xp, ledger_delta=moved, origin=origin):
        row.created_at = datetime.now(UTC)
        db.add(row)
        await db.flush()
        added.append(as_row((row.id, row.action, row.reference, row.xp, row.created_at)))
    return {"xp": [before, profile.xp], "level": [level, profile.level]}


async def take_off_what_is_gone(db: AsyncSession, profile: UserProfile) -> dict[str, list]:
    """What they wear of the trophies they no longer hold: column -> ``[before, after]``."""
    if not (profile.selected_title or profile.avatar_effect or profile.selected_badges):
        return {}
    stale = stale_decoration_updates(profile, await unlocked_achievement_ids(db, profile.user_id))
    changed = {column: [getattr(profile, column), value] for column, value in stale.items()}
    for column, value in stale.items():
        setattr(profile, column, value)
    return changed


async def write_player(db: AsyncSession, plan: PlayerPlan, as_of: datetime, asked: Asked) -> bool:
    """``False`` for somebody deleted since they were planned. Raises ``PlanOutdated``."""
    held = await hold_trophies(db, plan.user_id, [one.achievement_id for one in (*plan.given, *plan.redated, *plan.taken)])
    profile = await locked_profile(db, plan.user_id)
    if profile is None:
        return False
    after = _states_after(plan, held)
    await write_states(db, plan.user_id, held, after)
    removed = await remove_rows(
        db, plan.user_id, [row.id for row in plan.watch.deleted] if plan.watch else [],
        [one.achievement_id for one in (*plan.taken, *plan.redated)],
    )
    added = await add_rows(db, plan.user_id, _rows_to_add(plan, as_of, removed))
    became = await move_xp(db, profile, removed, added, FULL_RECALC_ORIGIN)
    # After their trophies and their profile, like a deletion of the account, that takes it along.
    await db.execute(delete(FullRecalcUndo).where(FullRecalcUndo.user_id == plan.user_id).execution_options(synchronize_session=False))
    db.add(FullRecalcUndo(
        user_id=plan.user_id, as_of=as_of, written_at=datetime.now(UTC),
        xp_removed=[row.told() for row in removed], xp_added=[row.told() for row in added],
        trophies={trophy_id: [told(held[trophy_id].state) if trophy_id in held else None, told(state)] for trophy_id, state in after.items()},
        decorations=await take_off_what_is_gone(db, profile),
    ))
    await note_player(db, plan, as_of, asked, **became)
    return True

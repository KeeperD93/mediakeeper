"""Gives everybody back what they had before the last recalculation, and lets them keep what they earned since.

Only what is still as the recalculation wrote it is touched: a trophy given or taken by hand since, one won again, a row
of XP somebody else rewrote stay as they are, and are told of. Then everything waits to be recalculated again. The
portal is closed: open, the next play of a member would give them back all that goes, on the day of that play.
"""
import logging
from collections.abc import Mapping
from datetime import datetime

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.full_recalc import (
    HISTORY_IMPORTED_KEY,
    NOTHING_TO_UNDO,
    RECALC_AWAITED_KEY,
    UNDO_FAILED,
    UNDO_UNCERTAIN,
    Step,
)
from models.portal.achievement import UserAchievement
from models.portal.full_recalc_undo import FullRecalcUndo
from models.portal.profile import UserProfile
from services.portal.admin_users_constants import ACTION_DEBUG_FULL_RECALC_UNDONE
from services.portal.profile_decorations import unlocked_achievement_ids
from services.portal.progress_notifications import nobody_told_of_the_top3
from services.portal.recalc_lock import recalculation
from services.portal.xp import (
    ACHIEVEMENT_XP_ACTION,
    achievement_xp_reference,
    locked_profile,
)
from services.settings import set_setting

from ._all_or_nothing import FullRecalcRefused, all_or_nothing
from ._apply import Told, refuse_unless_closed
from ._copy import load_undoable
from ._journal import Asked, load_renamed, load_runs, note_failure, note_undone
from ._ledger import add_rows, from_the_copy, remove_as_written
from ._write import State, hold_trophies, move_xp, take_off_what_is_gone, write_states

logger = logging.getLogger("mediakeeper.portal.full_recalc")

UNDO_ORIGIN = "full_recalc_undone"


async def undo_full_recalc(
    db: AsyncSession, *, as_of: datetime, asked: Asked, told: Told = lambda step, done, total: None,
) -> dict:
    """``as_of``: the moment the one to undo was about, as the admin saw it."""
    await refuse_unless_there(db, as_of)
    told(Step.WAITING, 0, 0)
    async with recalculation(db) as alone:
        await refuse_unless_there(alone, as_of)
        undone = await all_or_nothing(
            alone, lambda: undo_all(alone, as_of, asked, told), failed=UNDO_FAILED, uncertain=UNDO_UNCERTAIN,
            tell=lambda code: note_failure(alone, as_of, asked, code, action=ACTION_DEBUG_FULL_RECALC_UNDONE),
        )
    logger.info("[FULL_RECALC] undone: %s", undone)
    return undone


async def refuse_unless_there(db: AsyncSession, as_of: datetime) -> None:
    await refuse_unless_closed(db)
    there = await load_undoable(db)
    if there is None or there.as_of != as_of:
        raise FullRecalcRefused(NOTHING_TO_UNDO)


async def undo_all(db: AsyncSession, as_of: datetime, asked: Asked, told: Told) -> dict:
    """Everything, and sends it, as ``_apply.write_all`` does."""
    members, players, left, xp_left = list(await db.scalars(select(FullRecalcUndo.user_id).order_by(FullRecalcUndo.user_id))), 0, 0, 0
    undone, renamed = [run for run in await load_runs(db) if run.as_of >= as_of], await load_renamed(db, as_of)
    async with nobody_told_of_the_top3(db):
        for done, user_id in enumerate(members, 1):
            if as_it_is := await _give_back(db, user_id, as_of, asked, renamed):
                players += 1
                left += len(as_it_is["left"])
                xp_left += as_it_is["xp_left"]
            told(Step.WRITING, done, len(members))
    is_awaited = any(run.is_lifted for run in undone)
    if is_awaited and (since := undone[0].review.awaited_since):
        await set_setting(db, RECALC_AWAITED_KEY, since.isoformat(), commit=False)
    if imported_since := next((run.imported_since for run in undone if run.imported_since), None):
        # Over that of an import made since, that came later.
        await set_setting(db, HISTORY_IMPORTED_KEY, imported_since, commit=False)
    await db.execute(delete(FullRecalcUndo).execution_options(synchronize_session=False))
    summary = {"players": players, "gone": len(members) - players, "left": left, "xp_left": xp_left, "is_awaited": is_awaited or bool(imported_since)}
    await note_undone(db, as_of, asked, **summary)
    await db.flush()
    return {"as_of": as_of.isoformat(), **summary}


async def _give_back(db: AsyncSession, user_id: int, as_of: datetime, asked: Asked, renamed: Mapping[str, str]) -> dict | None:
    """What is left as it is of a member, ``None`` for one deleted since."""
    copy = (await db.execute(
        select(FullRecalcUndo.trophies, FullRecalcUndo.xp_removed, FullRecalcUndo.xp_added, FullRecalcUndo.decorations)
        .where(FullRecalcUndo.user_id == user_id)
    )).one_or_none()
    if copy is None:
        return None
    trophies = {trophy_id: (before and _state(before), _state(after)) for trophy_id, (before, after) in copy.trophies.items()}
    held = await hold_trophies(db, user_id, trophies.keys())
    profile = await locked_profile(db, user_id)
    if profile is None:
        return None
    back = {trophy_id: before for trophy_id, (before, after) in trophies.items() if trophy_id in held and _is_as_written(held[trophy_id].state, after)}
    await write_states(db, user_id, held, {trophy_id: before for trophy_id, before in back.items() if before})
    # Nothing was there before.
    await db.execute(
        delete(UserAchievement).where(UserAchievement.id.in_([held[trophy_id].id for trophy_id, before in back.items() if not before]))
        .execution_options(synchronize_session=False)
    )
    removed, xp_left = await remove_as_written(db, user_id, from_the_copy(copy.xp_added))
    paid = {achievement_xp_reference(trophy_id) for trophy_id in await unlocked_achievement_ids(db, user_id)}
    # One that only moved, taken by hand since: that leaves its XP, so does this.
    moved = {achievement_xp_reference(trophy_id) for trophy_id, (before, after) in trophies.items() if before and before["unlocked"] and after["unlocked"]}
    paid |= moved & {row.reference for row in removed}
    added = await add_rows(db, user_id, [
        # A trophy taken by hand since brings nothing back.
        row.named(renamed)._asdict() for row in from_the_copy(copy.xp_removed) if row.action != ACHIEVEMENT_XP_ACTION or row.reference in paid
    ])
    became = await move_xp(db, profile, removed, added, UNDO_ORIGIN)
    await _wear_again(db, profile, copy.decorations)
    as_it_is = {"left": sorted(trophies.keys() - back.keys()), "xp_left": xp_left}
    await note_undone(db, as_of, asked, user_id, **became, **as_it_is)
    return as_it_is


def _state(told: dict) -> State:
    return {**told, "unlocked_at": told["unlocked_at"] and datetime.fromisoformat(told["unlocked_at"])}


def _is_as_written(state: State, after: State) -> bool:
    """How far one to be earned is moves with each check: that is nobody's doing."""
    return state["unlocked"] == after["unlocked"] and state["unlocked_at"] == after["unlocked_at"]


async def _wear_again(db: AsyncSession, profile: UserProfile, decorations: dict[str, list]) -> None:
    """What was taken off, unless they chose something else since; and nothing of a trophy that goes."""
    for column, (before, after) in decorations.items():
        if getattr(profile, column) == after:
            setattr(profile, column, before)
    await take_off_what_is_gone(db, profile)

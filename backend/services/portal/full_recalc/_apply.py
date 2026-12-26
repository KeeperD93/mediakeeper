"""Applies the plan the admin saw: all of it in one transaction, or nothing.

In this order. Alone (``recalc_lock``), the plan is made again for the same moment, and refused when it is another one
than that of the simulation. A backup, without which nothing is written. Then every member, the copy it is undone from,
the journal and the mark that a recalculation is awaited, committed together. Cut on the way, whatever cuts it, nothing
of it is there; a commit that fails to answer may have written everything, and says so.

Nobody hears of it: no bell, no phone, no window.
"""
import logging
from collections.abc import Callable, Collection, Mapping
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.full_recalc import (
    APPLY_FAILED,
    APPLY_UNCERTAIN,
    BACKUP_INCOMPLETE,
    HISTORY_IMPORTED_KEY,
    MONTH_TURNED,
    PLAN_CHANGED,
    PORTAL_OPEN,
    RECALC_AWAITED_KEY,
    SIMULATION_STALE,
    ZONE_NOT_CHOSEN,
    Step,
)
from models.portal.full_recalc_undo import FullRecalcUndo
from services.backup.create import create_backup
from services.instance_time import get_instance_zone, to_local, zone_is_chosen
from services.portal.admin_users_audit import record_audit
from services.portal.admin_users_constants import ACTION_DEBUG_ACHIEVEMENT_UNLOCKED
from services.portal.maintenance import is_maintenance_enabled
from services.portal.progress_notifications import nobody_told_of_the_top3
from services.portal.recalc_lock import recalculation
from services.settings import get_setting, set_setting

from ._all_or_nothing import FullRecalcRefused, all_or_nothing
from ._apart import plan_apart
from ._journal import Asked, load_review, note_failure, note_player, note_run
from ._plan import Plan
from ._write import FULL_RECALC_ORIGIN, PlanOutdated, write_player

logger = logging.getLogger("mediakeeper.portal.full_recalc")

# The simulation is of a moment: what was watched since is not in it.
SIMULATION_LASTS = timedelta(hours=1)

# ``(step, done, total)``, from whichever thread works.
type Told = Callable[[Step, int, int], None]


async def refuse_unless_closed(db: AsyncSession) -> None:
    if not await is_maintenance_enabled(db):
        raise FullRecalcRefused(PORTAL_OPEN)


async def refuse_unless_ready(db: AsyncSession, as_of: datetime) -> None:
    """Asked before it begins, then once more before anything is written: minutes go by in between."""
    await refuse_unless_closed(db)
    zone = await get_instance_zone(db)
    if not zone_is_chosen(zone):
        raise FullRecalcRefused(ZONE_NOT_CHOSEN)
    now, then = to_local(datetime.now(UTC), zone), to_local(as_of, zone)
    if now is None or then is None or (now.year, now.month) != (then.year, then.month):
        # One more is finished, that the plan ranked nobody in.
        raise FullRecalcRefused(MONTH_TURNED)


def refuse_if_stale(as_of: datetime) -> None:
    if abs(datetime.now(UTC) - as_of) > SIMULATION_LASTS:
        raise FullRecalcRefused(SIMULATION_STALE)


async def apply_full_recalc(
    db: AsyncSession, *, as_of: datetime, plan: str, asked: Asked, keep: Collection[tuple[int, str]] = (),
    told: Told = lambda step, done, total: None,
) -> dict:
    """``as_of`` and ``plan``, the fingerprint, are those of the simulation; ``keep`` what the admin means to leave of
    what it takes back, ``(user_id, trophy)``: from then on, a gift."""
    refuse_if_stale(as_of)
    await refuse_unless_ready(db, as_of)
    told(Step.WAITING, 0, 0)
    async with recalculation(db) as alone:
        told(Step.PLANNING, 0, 0)
        found = await plan_apart(as_of, keep=keep, progress=lambda done, total: told(Step.PLANNING, done, total))
        if found.fingerprint != plan:
            raise FullRecalcRefused(PLAN_CHANGED)
        backup = None
        if any(not player.is_empty for player in found.players):
            told(Step.BACKING_UP, 0, 0)
            backup = await _back_up(db)
        await refuse_unless_ready(alone, as_of)
        applied = await all_or_nothing(
            alone, lambda: write_all(alone, found, backup, asked, told), failed=APPLY_FAILED, uncertain=APPLY_UNCERTAIN,
            tell=lambda code: note_failure(alone, as_of, asked, code, plan=found.fingerprint, backup=backup),
        )
    logger.info("[FULL_RECALC] applied: %s", applied)
    return applied


async def _back_up(db: AsyncSession) -> str:
    try:
        backup = await create_backup(db, label=FULL_RECALC_ORIGIN)
    except Exception as exc:
        logger.exception("[FULL_RECALC] backup failed: nothing applied")
        raise FullRecalcRefused(BACKUP_INCOMPLETE) from exc
    if not backup.complete:
        logger.error("[FULL_RECALC] backup %s lacks %s: nothing applied", backup.path.name, backup.failed)
        raise FullRecalcRefused(BACKUP_INCOMPLETE)
    logger.info("[FULL_RECALC] backup %s made before applying", backup.path.name)
    return backup.path.name


async def _no_longer_awaited(db: AsyncSession, marks: Mapping[str, str | None]) -> None:
    """Emptied, not taken away: the migration that sets the first would do so again."""
    for key, since in marks.items():
        if since:
            await set_setting(db, key, "", commit=False)


async def write_all(db: AsyncSession, plan: Plan, backup: str | None, asked: Asked, told: Told) -> dict:
    """Everything, and sends it: a row the database refuses fails here, and the commit only risks its answer."""
    awaited, imported = await get_setting(db, RECALC_AWAITED_KEY), await get_setting(db, HISTORY_IMPORTED_KEY)
    review = await load_review(db)
    # In the order of whatever writes several members (``gdpr.purge_pending_deletions``).
    changed = sorted((player for player in plan.players if not player.is_empty), key=lambda player: player.user_id)
    for user_id, trophy_id in plan.spared:
        await record_audit(
            db, target_user_id=user_id, action=ACTION_DEBUG_ACHIEVEMENT_UNLOCKED, payload={"achievement_id": trophy_id}, commit=False,
            **asked._asdict(),
        )
    written = []
    async with nobody_told_of_the_top3(db):
        for done, player in enumerate(changed, 1):
            try:
                if await write_player(db, player, plan.as_of, asked):
                    written.append(player)
            except PlanOutdated as exc:
                logger.warning("[FULL_RECALC] %s is no longer as the plan found it: nothing written", exc)
                raise FullRecalcRefused(PLAN_CHANGED) from exc
            told(Step.WRITING, done, len(changed))
    if changed:
        # The last one alone can be undone. A copy somebody holds goes with its member, who is leaving.
        former = select(FullRecalcUndo.user_id).where(FullRecalcUndo.as_of != plan.as_of).with_for_update(skip_locked=True)
        await db.execute(delete(FullRecalcUndo).where(FullRecalcUndo.user_id.in_(former)).execution_options(synchronize_session=False))
    for player in plan.players:
        if player.is_empty and player.not_reviewed:
            await note_player(db, player, plan.as_of, asked)
    # Those whose plan broke would never be recalculated: it goes on waiting for them.
    is_lifted = bool(awaited) and not plan.failed
    if not plan.failed:
        await _no_longer_awaited(db, {RECALC_AWAITED_KEY: awaited, HISTORY_IMPORTED_KEY: imported})
    applied = {
        "plan": plan.fingerprint, "backup": backup, "is_lifted": is_lifted, "players": len(written), "gone": len(changed) - len(written),
        **{kind: sum(len(getattr(player, kind)) for player in written) for kind in ("given", "redated", "taken")},
        "spared": len(plan.spared),
    }
    await note_run(
        db, plan.as_of, asked, awaited_since=review.awaited_since or (datetime.fromisoformat(awaited) if awaited else None),
        imported_since=imported or None, broken=plan.failed, **applied,
    )
    await db.flush()
    return {"as_of": plan.as_of.isoformat(), "broken": len(plan.failed), **applied}

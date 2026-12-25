"""Simulate, then apply, the correction of the trophies the UTC clock gave wrongly.

Simulating plans every player in a read-only transaction, then rolls it back. Applying
plans the same way, refuses a plan the admin has not seen, backs up (a backup that fails
or lacks a part refuses the apply), then plans each player again in their own
transaction, under the lock of their profile, and writes that plan unless it takes a
trophy the admin was not shown: a player is corrected entirely or not at all, and a
second run finds nothing left. The audit row of each player keeps what undoing them
would need.
"""
import logging
from dataclasses import replace
from datetime import datetime

from sqlalchemy import delete, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from constants.zone_correction import ALREADY_RUNNING, BACKUP_INCOMPLETE, PLAN_CHANGED
from core.datetimes import to_utc
from models.portal.achievement import UserAchievement
from models.portal.profile import UserProfile
from models.portal.xp_ledger import XpLedger
from services.backup.create import create_backup
from services.portal.admin_users_audit import record_audit
from services.portal.admin_users_constants import (
    ACTION_DEBUG_ZONE_CORRECTION,
    ACTION_DEBUG_ZONE_CORRECTION_PLAYER,
)
from services.portal.daily_digest import invalidate_cache
from services.portal.recalc_lock import RECALC_LOCK
from services.portal.xp import (
    ACHIEVEMENT_XP_ACTION,
    achievement_xp_reference,
    level_from_xp,
    record_floor_adjustment,
)

from ._context import Context, ZoneCorrectionRefused, build_context, load_admin_gifts
from ._plan import PlayerPlan, plan_all, plan_player
from ._summary import summarize

logger = logging.getLogger("mediakeeper.portal.zone_correction")

# Names this tool in the reference of the rows it leaves behind.
ZONE_CORRECTION_ORIGIN = "zone_correction"

BACKUP_LABEL = "zone_correction"
# Shared with the watch XP recalculation: one of them at a time.
_apply_lock = RECALC_LOCK


class _PlanGrew(Exception):
    """Under the lock, a player's plan takes a trophy the admin was not shown."""


def _is_postgres(db: AsyncSession) -> bool:
    return db.get_bind().dialect.name == "postgresql"


async def _plan_read_only(db: AsyncSession) -> tuple[Context, list[PlayerPlan], int]:
    await db.commit()  # what the request read so far; SET TRANSACTION must come first
    if _is_postgres(db):
        await db.execute(text("SET TRANSACTION READ ONLY"))
    try:
        ctx = await build_context(db)
        plans, failed = await plan_all(db, ctx)
    finally:
        await db.rollback()
    return ctx, plans, failed


async def simulate_zone_correction(db: AsyncSession) -> dict:
    ctx, plans, failed = await _plan_read_only(db)
    return summarize(ctx, plans, failed)


def _iso(moment: datetime | None) -> str | None:
    utc = to_utc(moment)
    return utc.isoformat() if utc else None


async def _trophies_before(db: AsyncSession, user_id: int, trophies: list[str]) -> dict[str, dict]:
    """What the writing is about to erase from these trophies."""
    stmt = select(
        UserAchievement.achievement_id, UserAchievement.unlocked_at, UserAchievement.progress, UserAchievement.notified,
    ).where(UserAchievement.user_id == user_id, UserAchievement.achievement_id.in_(trophies))
    if _is_postgres(db):
        # In the order a check announces them one by one (``notify_unlocks``), instead of deadlocking.
        stmt = stmt.order_by(UserAchievement.id).with_for_update()
    return {
        row.achievement_id: {"unlocked_at": _iso(row.unlocked_at), "progress": row.progress, "notified": row.notified}
        for row in await db.execute(stmt)
    }


async def _apply_player(
    db: AsyncSession, ctx: Context, user_id: int, confirmed: set[str], audit: dict,
) -> PlayerPlan | None:
    """Plan and write one player in one transaction; ``None`` when nothing was left to take.

    Raises ``_PlanGrew``, the player untouched, when the plan goes beyond ``confirmed``.
    """
    stmt = (
        select(UserProfile).where(UserProfile.user_id == user_id)
        .execution_options(populate_existing=True)
    )
    if _is_postgres(db):
        stmt = stmt.with_for_update()
    profile = (await db.execute(stmt)).scalar_one_or_none()
    plan = None
    if profile:
        # The gifts were read before the backup, which takes time: a trophy given back by
        # hand meanwhile must stay. A hand unlock takes no lock, so the last instants remain.
        gifts = await load_admin_gifts(db, user_id)
        plan = await plan_player(db, replace(ctx, admin_gifts=gifts), profile)
    if plan is None or not plan.removed:
        await db.rollback()
        return None
    if plan.removed.keys() - confirmed:
        await db.rollback()
        raise _PlanGrew

    undo = {
        "trophies": await _trophies_before(db, user_id, list(plan.removed)),
        "decorations": {column: getattr(profile, column) for column in plan.decorations},
    }
    for achievement_id, progress in plan.removed.items():
        await db.execute(
            update(UserAchievement)
            .where(UserAchievement.user_id == user_id, UserAchievement.achievement_id == achievement_id)
            # Earned again later, it is announced like any other.
            .values(unlocked=False, unlocked_at=None, notified=False, progress=progress)
            .execution_options(synchronize_session="fetch")
        )
    # What the deletion really took, not what was read before the lock.
    taken = (await db.execute(
        delete(XpLedger)
        .where(
            XpLedger.user_id == user_id,
            XpLedger.action == ACHIEVEMENT_XP_ACTION,
            XpLedger.reference.in_([achievement_xp_reference(a) for a in plan.removed]),
        )
        .returning(XpLedger.id, XpLedger.reference, XpLedger.xp, XpLedger.created_at)
    )).all()
    plan.xp_removed = sum(row.xp for row in taken)
    undo["ledger"] = [
        {"id": row.id, "reference": row.reference, "xp": row.xp, "created_at": _iso(row.created_at)}
        for row in sorted(taken, key=lambda row: row.reference)
    ]
    profile.xp = plan.xp_after
    profile.level = level_from_xp(profile.xp)
    for column, value in plan.decorations.items():
        setattr(profile, column, value)
    adjustment = await record_floor_adjustment(
        db, user_id, xp_before=plan.xp, xp_after=plan.xp_after,
        ledger_delta=-plan.xp_removed, origin=ZONE_CORRECTION_ORIGIN,
    )
    await record_audit(
        db, target_user_id=user_id, action=ACTION_DEBUG_ZONE_CORRECTION_PLAYER,
        payload={
            "removed": sorted(plan.direct),
            "cascade": sorted(plan.cascade),
            "xp_removed": plan.xp - plan.xp_after,
            # Only when the floor played: an ordinary write says nothing of it.
            **({"floor_adjustment": adjustment} if adjustment else {}),
            "xp": [plan.xp, plan.xp_after],
            "level": [plan.level, profile.level],
            "decorations": sorted(plan.decorations),
            "undo": undo,
        },
        commit=False, **audit,
    )
    await db.commit()
    invalidate_cache(user_id)
    return plan


async def _journal_run(db: AsyncSession, payload: dict, audit: dict) -> None:
    """The overall row, once every player is written with their own: should it fail, the admin is
    told what was done all the same."""
    try:
        await record_audit(
            db, target_user_id=None, action=ACTION_DEBUG_ZONE_CORRECTION, payload=payload, commit=True, **audit,
        )
    except Exception:
        logger.exception("[ZONE_CORRECTION] the overall journal may be missing, backup %s", payload["backup"])


async def apply_zone_correction(
    db: AsyncSession, *, timezone: str, plan: str,
    admin_user_id: int, ip: str | None, user_agent: str | None,
) -> dict:
    if _apply_lock.locked():
        raise ZoneCorrectionRefused(ALREADY_RUNNING)
    async with _apply_lock:
        ctx, plans, failed = await _plan_read_only(db)
        summary = summarize(ctx, plans, failed)
        if (timezone, plan) != (summary["timezone"], summary["plan"]):
            raise ZoneCorrectionRefused(PLAN_CHANGED)
        # The plan just matched the one the admin saw: nothing beyond it may be taken.
        confirmed = {p.user_id: set(p.removed) for p in plans if p.removed}
        if not confirmed:
            nothing = {"players": 0, "removed": 0, "xp_removed": 0, "failed": 0, "changed": 0}
            return {**summary, "backup": None, "applied": nothing}

        try:
            backup = await create_backup(db, label=BACKUP_LABEL)
        except Exception as exc:
            logger.exception("[ZONE_CORRECTION] backup failed: nothing applied")
            raise ZoneCorrectionRefused(BACKUP_INCOMPLETE) from exc
        if not backup.complete:
            logger.error("[ZONE_CORRECTION] backup %s lacks %s: nothing applied", backup.path.name, backup.failed)
            raise ZoneCorrectionRefused(BACKUP_INCOMPLETE)

        audit = {"admin_user_id": admin_user_id, "ip": ip, "user_agent": user_agent}
        done: list[PlayerPlan] = []
        errors = changed = 0
        for user_id, shown in confirmed.items():
            try:
                if applied := await _apply_player(db, ctx, user_id, shown, audit):
                    done.append(applied)
            except _PlanGrew:
                logger.warning("[ZONE_CORRECTION] player %s changed since the plan: left as is", user_id)
                changed += 1
            except Exception:
                await db.rollback()
                logger.exception("[ZONE_CORRECTION] player %s not corrected", user_id)
                errors += 1
        applied = {
            "players": len(done),
            "removed": sum(len(p.removed) for p in done),
            "xp_removed": sum(p.xp - p.xp_after for p in done),
            "failed": errors,
            "changed": changed,
        }
        await _journal_run(db, {
            "timezone": ctx.zone_name, "zone_saved_at": summary["zone_saved_at"],
            "plan": summary["plan"], "backup": backup.path.name, **applied,
        }, audit)
        logger.info("[ZONE_CORRECTION] applied: %s, backup %s", applied, backup.path.name)
        return {**summary, "backup": backup.path.name, "applied": applied}

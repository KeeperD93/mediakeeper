"""What the recalculations say of themselves in the journal, and what they leave to the next one.

What was won by mistake goes once: another finds the trophies that nothing could tell of the first time, and the
members whose plan broke, and leaves the rest alone. An undone one leaves everything to do again.
"""
from collections import defaultdict
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from datetime import datetime
from itertools import takewhile
from typing import Any, NamedTuple

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.full_recalc import LAST_TRACES
from models.portal.audit import AdminAuditLog
from services.portal.admin_users_audit import record_audit
from services.portal.admin_users_constants import (
    ACTION_DEBUG_FULL_RECALC,
    ACTION_DEBUG_FULL_RECALC_PLAYER,
    ACTION_DEBUG_FULL_RECALC_UNDONE,
    ACTION_DEBUG_FULL_RECALC_UNDONE_PLAYER,
    ACTION_SYSTEM_HISTORY_RELINKED,
)

from ._outcome import PlayerPlan

# In the line of one that wrote nothing: why.
_ERROR = "error"


class Asked(NamedTuple):
    """Who asked for it, and from where."""

    admin_user_id: int | None
    ip: str | None = None
    user_agent: str | None = None


@dataclass(frozen=True)
class Review:
    """What is left to be judged by other rules than those it was won by."""

    # When the installation began to follow the rules of today, once one has run.
    awaited_since: datetime | None = None
    # Member -> the trophies nothing could tell of, ``None`` for all of theirs. ``None`` as long as none has run.
    left: Mapping[int, Collection[str] | None] | None = None

    def left_of(self, user_id: int) -> Collection[str] | None:
        """``None`` for all of them."""
        return None if self.left is None else self.left.get(user_id, frozenset())


class Run(NamedTuple):
    """One that was applied."""

    as_of: datetime
    # Whether the mark that one is awaited went with it.
    is_lifted: bool
    review: Review
    # What the mark of an import said, if there was one.
    imported_since: str | None = None


async def load_runs(db: AsyncSession) -> list[Run]:
    """Oldest first. An undone one never was, nor those since: they had found nothing to write."""
    rows = await db.execute(
        select(AdminAuditLog.action, AdminAuditLog.target_user_id, AdminAuditLog.payload)
        .where(AdminAuditLog.action.in_((ACTION_DEBUG_FULL_RECALC, ACTION_DEBUG_FULL_RECALC_PLAYER, ACTION_DEBUG_FULL_RECALC_UNDONE)))
        .order_by(AdminAuditLog.id)
    )
    runs, not_told = [], defaultdict(dict)
    for action, user_id, said in rows:
        as_of = said["as_of"]
        if action == ACTION_DEBUG_FULL_RECALC_PLAYER:
            not_told[as_of][user_id] = frozenset(said["not_reviewed"])
        elif _ERROR in said:
            continue
        elif action == ACTION_DEBUG_FULL_RECALC_UNDONE:
            runs = list(takewhile(lambda run, undone=as_of: run.as_of.isoformat() != undone, runs))
        else:
            before = runs[-1].review if runs else Review()
            broken = {user_id: before.left_of(user_id) for user_id in said["broken"]}
            since = said["awaited_since"] and datetime.fromisoformat(said["awaited_since"])
            runs.append(Run(datetime.fromisoformat(as_of), said["is_lifted"], Review(since, not_told[as_of] | broken), said.get("imported_since")))
    return runs


async def load_review(db: AsyncSession) -> Review:
    """What the last one left, that knows what those before it did."""
    runs = await load_runs(db)
    return runs[-1].review if runs else Review()


async def load_renamed(db: AsyncSession, as_of: datetime) -> dict[str, str]:
    """Title -> the id the media server gave it since this recalculation: its plays bear it, and their rows of XP."""
    renamed: dict[str, str] = {}
    for action, said in await db.execute(
        select(AdminAuditLog.action, AdminAuditLog.payload)
        .where(AdminAuditLog.action.in_((ACTION_DEBUG_FULL_RECALC, ACTION_SYSTEM_HISTORY_RELINKED))).order_by(AdminAuditLog.id)
    ):
        if action == ACTION_DEBUG_FULL_RECALC:
            renamed = {} if said["as_of"] == as_of.isoformat() else renamed
        else:
            moved = {old: one["to"] for old, one in said["items"].items()}
            renamed = moved | {old: moved.get(new, new) for old, new in renamed.items()}
    return renamed


async def note_player(db: AsyncSession, plan: PlayerPlan, as_of: datetime, asked: Asked, **became: Any) -> None:
    """One line on whoever changed, or holds what nothing could tell of. ``became``: what the writing made of them."""
    payload = {
        "as_of": as_of.isoformat(), **became,
        "given": [one.achievement_id for one in plan.given],
        "redated": [one.achievement_id for one in plan.redated],
        "taken": {one.achievement_id: one.reason for one in plan.taken},
        "not_reviewed": list(plan.not_reviewed),
    }
    if plan.last_traces:
        payload[LAST_TRACES] = [{"action": row.action, "reference": row.reference, "created_at": row.at.isoformat()} for row in plan.last_traces]
    await record_audit(db, target_user_id=plan.user_id, action=ACTION_DEBUG_FULL_RECALC_PLAYER, payload=payload, commit=False, **asked._asdict())


async def note_run(
    db: AsyncSession, as_of: datetime, asked: Asked, *, awaited_since: datetime | None, broken: Collection[int], **told: Any,
) -> None:
    """After the lines of the members. The caller commits them together."""
    await record_audit(
        db, target_user_id=None, action=ACTION_DEBUG_FULL_RECALC, commit=False, **asked._asdict(), payload={
            "as_of": as_of.isoformat(), "awaited_since": awaited_since.isoformat() if awaited_since else None, "broken": list(broken), **told,
        },
    )


async def note_undone(db: AsyncSession, as_of: datetime, asked: Asked, user_id: int | None = None, **told: Any) -> None:
    """The line of a member, or the one on all of them. The caller commits them together."""
    action = ACTION_DEBUG_FULL_RECALC_UNDONE_PLAYER if user_id else ACTION_DEBUG_FULL_RECALC_UNDONE
    await record_audit(db, target_user_id=user_id, action=action, payload={"as_of": as_of.isoformat(), **told}, commit=False, **asked._asdict())


async def note_failure(
    db: AsyncSession, as_of: datetime, asked: Asked, code: str, *, action: str = ACTION_DEBUG_FULL_RECALC, **told: Any,
) -> None:
    await record_audit(
        db, target_user_id=None, action=action, commit=True, **asked._asdict(), payload={"as_of": as_of.isoformat(), _ERROR: code, **told},
    )

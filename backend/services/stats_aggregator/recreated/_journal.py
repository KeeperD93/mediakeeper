"""What a relink moved, kept so that it can be undone.

Once two ids are one, nothing in the history says which plays came from where. The admin
audit trail does: it is written in the transaction of the relink, it outlives a restart, and
a backup carries it.
"""
from itertools import batched
from typing import NamedTuple

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.playback_stats import PlaybackSession
from models.portal.audit import AdminAuditLog
from services.portal.admin_users_audit import record_audit
from services.portal.admin_users_constants import ACTION_SYSTEM_HISTORY_RELINKED

# How many values one query looks for: PostgreSQL takes 32 767 at most.
CHUNK = 1000


async def _plays_under(db: AsyncSession, moved: dict[str, str]) -> dict[str, dict]:
    """``{old id: {"to": new id, "plays": [ids]}}``."""
    kept = {old: {"to": new, "plays": []} for old, new in moved.items()}
    for olds in batched(moved, CHUNK, strict=False):
        rows = await db.execute(
            select(PlaybackSession.item_id, PlaybackSession.id)
            .where(PlaybackSession.item_id.in_(olds)).order_by(PlaybackSession.id)
        )
        for old, play_id in rows:
            kept[old]["plays"].append(play_id)
    return kept


class Renamed(NamedTuple):
    """The series whose name a play took, and that name."""

    series_id: str
    name: str


async def plays_named_by_us(db: AsyncSession) -> dict[int, Renamed]:
    """Those a relink gave another name of series. Not those of an earlier version, whose journal lists the moves by the
    former name, without their series: it did not write its id on all the plays it renamed."""
    ours: dict[int, Renamed] = {}
    for moves in await db.scalars(
        select(AdminAuditLog.payload["series"]).where(AdminAuditLog.action == ACTION_SYSTEM_HISTORY_RELINKED).order_by(AdminAuditLog.id)
    ):
        if isinstance(moves, list):
            ours |= {play: Renamed(move["of"], move["to"]) for move in moves for play in move["plays"]}
    return ours


async def journal_relink(
    db: AsyncSession, pairs: dict[str, str], names: list[dict], series_ids: list[dict], found: list[dict],
    *, admin_user_id: int | None,
) -> None:
    """Note which plays are about to change id, series name and series id. To call before the rewrite;
    the caller commits both. The watched titles and the pauses follow their plays, and the XP
    its watched titles: the plays are enough to find them all again. ``found``: what told each series,
    to find again all that one rule was wrong about."""
    await record_audit(
        db, admin_user_id=admin_user_id, target_user_id=None, action=ACTION_SYSTEM_HISTORY_RELINKED,
        payload={"items": await _plays_under(db, pairs), "series": names, "series_ids": series_ids, "found": found},
        commit=False,
    )

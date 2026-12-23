"""What a relink moved, kept so that it can be undone.

Once two ids are one, nothing in the history says which plays came from where. The admin
audit trail does: it is written in the transaction of the relink, it outlives a restart, and
a backup carries it.
"""
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.playback_stats import PlaybackSession
from services.portal.admin_users_audit import record_audit
from services.portal.admin_users_constants import ACTION_SYSTEM_HISTORY_RELINKED

# How many values one query looks for: PostgreSQL takes 32 767 at most.
CHUNK = 1000


async def _plays_under(db: AsyncSession, column, moved: dict[str, str]) -> dict[str, dict]:
    """``{old: {"to": new, "plays": [ids]}}`` for the plays ``column`` holds under each old value."""
    kept = {old: {"to": new, "plays": []} for old, new in moved.items()}
    olds = list(moved)
    for start in range(0, len(olds), CHUNK):
        rows = await db.execute(
            select(column, PlaybackSession.id)
            .where(column.in_(olds[start:start + CHUNK])).order_by(PlaybackSession.id)
        )
        for old, play_id in rows:
            kept[old]["plays"].append(play_id)
    return kept


async def journal_relink(
    db: AsyncSession, pairs: dict[str, str], names: dict[str, str], series_moves: list[dict],
    *, admin_user_id: int | None,
) -> None:
    """Note which plays are about to change id, series name and series id. To call before the rewrite;
    the caller commits both. The watched titles and the pauses follow their plays, and the XP
    its watched titles: the plays are enough to find them all again."""
    await record_audit(
        db, admin_user_id=admin_user_id, target_user_id=None, action=ACTION_SYSTEM_HISTORY_RELINKED,
        payload={
            "items": await _plays_under(db, PlaybackSession.item_id, pairs),
            "series": await _plays_under(db, PlaybackSession.series_name, names),
            "series_ids": series_moves,
        },
        commit=False,
    )

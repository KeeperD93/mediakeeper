"""What everybody had before the last recalculation, for an admin to take it back."""
from datetime import UTC, datetime, timedelta
from typing import NamedTuple

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.full_recalc import UNDO_KEPT_FOR
from core.datetimes import to_utc
from models.portal.full_recalc_undo import FullRecalcUndo


class Undoable(NamedTuple):
    """The one that can be undone: the moment it was about, that names it, and until when."""

    as_of: datetime
    until: datetime


async def load_undoable(db: AsyncSession) -> Undoable | None:
    as_of, written_at = map(to_utc, (await db.execute(select(func.min(FullRecalcUndo.as_of), func.min(FullRecalcUndo.written_at)))).one())
    if as_of is None or written_at is None or datetime.now(UTC) > written_at + UNDO_KEPT_FOR:
        return None
    return Undoable(as_of, written_at + UNDO_KEPT_FOR)


async def drop_old_copies(db: AsyncSession) -> int:
    """Those too old for the recalculation to be undone, a day later: it may just have begun to be. The caller commits."""
    dropped = await db.execute(delete(FullRecalcUndo).where(FullRecalcUndo.written_at < datetime.now(UTC) - UNDO_KEPT_FOR - timedelta(days=1)))
    return dropped.rowcount

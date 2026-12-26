"""What everybody had before the last recalculation, for an admin to take it back."""
from datetime import UTC, datetime

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from constants.full_recalc import UNDO_KEPT_FOR
from models.portal.full_recalc_undo import FullRecalcUndo


async def drop_old_copies(db: AsyncSession) -> int:
    """Those too old for the recalculation to be undone. The caller commits."""
    dropped = await db.execute(delete(FullRecalcUndo).where(FullRecalcUndo.written_at < datetime.now(UTC) - UNDO_KEPT_FOR))
    return dropped.rowcount

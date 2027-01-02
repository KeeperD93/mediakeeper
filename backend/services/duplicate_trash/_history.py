"""What the history of the Duplicates page says of each gesture."""
import logging

from sqlalchemy.ext.asyncio import AsyncSession

from models.duplicate_cleanup import DoublonCleanup

from ._cards import shown
from ._gestures import Done

logger = logging.getLogger("mediakeeper.duplicates")


async def remember(db: AsyncSession, action: str, done: Done) -> None:
    """Never makes a gesture fail: the file has moved already."""
    try:
        db.add(DoublonCleanup(
            title=_kept(done.title), filename=_kept(done.name), size_bytes=done.size, action=action,
        ))
        await db.commit()
    except Exception:
        await db.rollback()
        logger.exception("[DUPLICATES] Not in the history (%s): %r", action, done.name)


def _kept(text: str) -> str:
    """What the database can hold of a text."""
    return shown(text.replace("\0", ""))

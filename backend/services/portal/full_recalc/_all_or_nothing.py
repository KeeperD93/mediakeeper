"""The one transaction a recalculation, or its undoing, is written in."""
import logging
from collections.abc import Awaitable, Callable

from sqlalchemy.ext.asyncio import AsyncSession

from core.errors import CodedError
from services.portal import daily_digest_cache

logger = logging.getLogger("mediakeeper.portal.full_recalc")


class FullRecalcRefused(CodedError):
    """``code`` tells the client why; nothing is written, unless it is uncertain."""


async def all_or_nothing(
    db: AsyncSession, write: Callable[[], Awaitable[dict]], *, failed: str, uncertain: str, tell: Callable[[str], Awaitable[None]],
) -> dict:
    """What ``write`` answers, once committed. Refused with the code ``failed`` when it breaks, and ``uncertain`` when
    the commit does not answer; ``tell`` writes that one down, and commits it."""
    try:
        written = await write()
    except FullRecalcRefused:
        await db.rollback()
        raise
    except Exception as exc:
        logger.exception("[FULL_RECALC] %s, nothing written", failed)
        await _tell(db, tell, failed)
        raise FullRecalcRefused(failed) from exc
    try:
        try:
            await db.commit()
        finally:
            # Even failed or cancelled, it may have written.
            daily_digest_cache.clear_cache()
    except Exception as exc:
        logger.exception("[FULL_RECALC] %s: the commit did not answer", uncertain)
        await _tell(db, tell, uncertain)
        raise FullRecalcRefused(uncertain) from exc
    return written


async def _tell(db: AsyncSession, tell: Callable[[str], Awaitable[None]], code: str) -> None:
    """On a lost connection it cannot be told: the log has it already."""
    try:
        await db.rollback()
        await tell(code)
    except Exception:
        logger.exception("[FULL_RECALC] the journal may not tell of the failure")

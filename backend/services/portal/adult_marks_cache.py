"""The titles an admin confirmed as adult by hand, held in memory for ``adult_filter``.

Every list, search and request needs them, so none of those asks the database: they
are read at startup, then again each time a decision is saved.
"""
import asyncio

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.adult_marks import MARK_CONFIRMED
from core.database import AsyncSessionLocal, release_connection
from models.portal.adult_mark import AdultMark
from services.portal.adult_filter import MarkedTitles

_known: MarkedTitles | None = None
_reads = 0  # how many reads of the database have begun
_kept = 0  # the one ``_known`` comes from
_first_read = asyncio.Lock()


async def refresh_confirmed_marks(db: AsyncSession) -> MarkedTitles:
    """Read them again. Of two reads at once the last begun is kept, whichever ends
    last: it began after every decision the other one could know of."""
    global _known, _kept, _reads
    _reads += 1
    this_read = _reads
    rows = await db.execute(
        select(AdultMark.tmdb_id, AdultMark.media_type)
        .where(AdultMark.status == MARK_CONFIRMED)
    )
    marks = frozenset((row.tmdb_id, row.media_type) for row in rows)
    if this_read > _kept:
        _known, _kept = marks, this_read
    return marks


async def confirmed_marks(db: AsyncSession) -> MarkedTitles:
    """``db``, the caller's session, is only told to give its connection back when the
    titles must be read: held while waiting for another one, a few would block them all."""
    if _known is not None:
        return _known
    await release_connection(db)
    async with _first_read:
        if _known is not None:
            return _known
        # Never the caller's session: some lists fetch their two halves at once on it.
        async with AsyncSessionLocal() as own:
            return await refresh_confirmed_marks(own)


def forget_confirmed_marks() -> None:
    """Trust the memory no longer: the next reader asks the database."""
    global _known, _kept
    _known, _kept = None, _reads

"""The titles an admin confirmed as adult by hand, held in memory for ``adult_filter``.

Every list, search and request needs them, so they are not asked of the database each
time: they are read at startup, each time a decision is saved, and again after a minute.
The administrator decides in the web server, and the background tasks, which announce
the titles, run in a process of their own: that minute is how they hear of it.
"""
import asyncio
from time import monotonic
from typing import Final

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.adult_marks import MARK_CONFIRMED
from core.database import AsyncSessionLocal, release_connection
from models.portal.adult_mark import AdultMark
from services.portal.adult_filter import MarkedTitles

_TRUSTED_FOR_S: Final[float] = 60.0

_known: MarkedTitles | None = None
_read_at = 0.0
_reads = 0  # how many reads of the database have begun
_kept = 0  # the one ``_known`` comes from
_first_read = asyncio.Lock()


async def refresh_confirmed_marks(db: AsyncSession) -> MarkedTitles:
    """Read them again. Of two reads at once the last begun is kept, whichever ends
    last: it began after every decision the other one could know of."""
    global _known, _kept, _read_at, _reads
    _reads += 1
    this_read, begun = _reads, monotonic()
    rows = await db.execute(
        select(AdultMark.tmdb_id, AdultMark.media_type)
        .where(AdultMark.status == MARK_CONFIRMED)
    )
    marks = frozenset((row.tmdb_id, row.media_type) for row in rows)
    if this_read > _kept:
        _known, _kept, _read_at = marks, this_read, begun
    return marks


def _remembered() -> MarkedTitles | None:
    return _known if monotonic() - _read_at < _TRUSTED_FOR_S else None


async def confirmed_marks(db: AsyncSession) -> MarkedTitles:
    """``db``, the caller's session, is only told to give its connection back when the
    titles must be read: held while waiting for another one, a few would block them all."""
    if (known := _remembered()) is not None:
        return known
    await release_connection(db)
    async with _first_read:
        if (known := _remembered()) is not None:
            return known
        # Never the caller's session: some lists fetch their two halves at once on it.
        async with AsyncSessionLocal() as own:
            return await refresh_confirmed_marks(own)


def forget_confirmed_marks() -> None:
    """Trust the memory no longer: the next reader asks the database."""
    global _known, _kept
    _known, _kept = None, _reads

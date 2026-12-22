"""The titles an admin confirmed as adult by hand, held in memory for ``adult_filter``.

Every list, search and request reads them, so they are fetched once and forgotten as
soon as an admin decides something. The expiry is only a net, for a database changed
behind the application's back (a dump loaded by hand).
"""
from sqlalchemy import select

from constants.adult_marks import MARK_CONFIRMED
from core.database import AsyncSessionLocal
from core.ttl_cache import TTLCache, clear_tmdb_lists
from models.portal.adult_mark import AdultMark
from services.portal.adult_filter import MarkedTitles

_CONFIRMED_TTL_SEC = 15 * 60
_KEY = "confirmed"

_confirmed = TTLCache(_CONFIRMED_TTL_SEC)


async def _load() -> MarkedTitles:
    # Never the caller's session: some lists fetch their two halves in parallel on it.
    async with AsyncSessionLocal() as db:
        rows = await db.execute(
            select(AdultMark.tmdb_id, AdultMark.media_type)
            .where(AdultMark.status == MARK_CONFIRMED)
        )
        return frozenset((row.tmdb_id, row.media_type) for row in rows)


async def confirmed_marks() -> MarkedTitles:
    return await _confirmed.get_or_set(_KEY, _load)


def forget_confirmed_marks() -> None:
    """Call once a decision is saved. The TMDB lists go too: they are kept already
    filtered, for up to six hours."""
    _confirmed.invalidate()
    clear_tmdb_lists()

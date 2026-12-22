"""The TMDB lists kept in memory, as each viewer may see them now."""
from collections.abc import Awaitable, Callable
from functools import wraps

from sqlalchemy.ext.asyncio import AsyncSession

from core.ttl_cache import cached_tmdb_list
from services.portal.adult_filter import drop_titles
from services.portal.adult_marks_cache import confirmed_marks
from services.portal.requests_blacklist import blocked_titles

type _ListOf = Callable[..., Awaitable[list[dict]]]


async def as_seen_now(
    db: AsyncSession, items: list[dict], *, include_adult: bool,
) -> list[dict]:
    """Minus the titles an admin blocked and, for a viewer who hides adult content, those
    confirmed as adult by hand."""
    hidden = await blocked_titles(db)
    if not include_adult:
        hidden |= await confirmed_marks(db)
    return drop_titles(items, hidden)


def kept_tmdb_list(ttl_seconds: float) -> Callable[[_ListOf], _ListOf]:
    """``cached_tmdb_list``, minus the titles an admin took out.

    They are taken out at each read, never before storing: a decision then applies
    at once, both ways, during a TMDB outage too, and no list has to be fetched again.
    """
    def deco(fn: _ListOf) -> _ListOf:
        cached = cached_tmdb_list(ttl_seconds)(fn)

        @wraps(cached)
        async def wrapper(db: AsyncSession, *args, include_adult: bool = False, **kwargs):
            items = await cached(db, *args, include_adult=include_adult, **kwargs)
            return await as_seen_now(db, items, include_adult=include_adult)

        return wrapper

    return deco

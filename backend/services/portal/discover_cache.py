"""The TMDB lists kept in memory, as each viewer may see them now."""
from collections.abc import Awaitable, Callable
from functools import wraps

from sqlalchemy.ext.asyncio import AsyncSession

from core.ttl_cache import cached_tmdb_list
from services.portal.adult_filter import drop_marked
from services.portal.adult_marks_cache import confirmed_marks

type _ListOf = Callable[..., Awaitable[list[dict]]]


def kept_tmdb_list(ttl_seconds: float) -> Callable[[_ListOf], _ListOf]:
    """``cached_tmdb_list``, minus the titles confirmed as adult by hand.

    They are taken out at each read, never before storing: a decision then applies
    at once, both ways, and no list has to be fetched again.
    """
    def deco(fn: _ListOf) -> _ListOf:
        cached = cached_tmdb_list(ttl_seconds)(fn)

        @wraps(cached)
        async def wrapper(db: AsyncSession, *args, include_adult: bool = False, **kwargs):
            items = await cached(db, *args, include_adult=include_adult, **kwargs)
            return items if include_adult else drop_marked(items, await confirmed_marks(db))

        return wrapper

    return deco

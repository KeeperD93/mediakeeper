"""
Async-safe in-memory TTL cache.

Intended for short-lived caching of expensive, server-global read paths
(e.g. TMDB list endpoints) where staleness of a few minutes is acceptable.

Key design points:
  - Per-instance TTL, one instance per logical dataset.
  - A source that fails costs nothing already known: the last good value stays,
    and the source is left alone for a few minutes.
  - One caller at a time asks the source for a key. The others get the last good
    value meanwhile, and only wait when there is none.
  - The decorator variant ignores the first positional argument (assumed
    to be the DB session) when building the cache key, so sessions from
    different requests don't fragment the cache.
"""
import asyncio
import time
from collections import defaultdict
from functools import wraps
from typing import Any, Awaitable, Callable

from core.database import release_connection

# How long a source that failed is left alone.
_RETRY_SEC = 5 * 60


class SourceUnavailable(Exception):
    """Raised by the function computing a list whose source did not answer: nothing it
    has is worth keeping, a partial list included."""

    retry_after: float = _RETRY_SEC


class SourceNotSet(SourceUnavailable):
    """The source lacks a setting only an administrator can give: it is asked again at
    each read, so that giving it shows at once."""

    retry_after = 0


class TTLCache:
    def __init__(self, ttl_seconds: float):
        self.ttl = float(ttl_seconds)
        self._data: dict[str, tuple[float, Any]] = {}  # key -> (good until, value)
        self._locks: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)

    def is_fresh(self, key: str) -> bool:
        entry = self._data.get(key)
        return entry is not None and time.monotonic() < entry[0]

    async def get_or_set[T](self, key: str, factory: Callable[[], Awaitable[T]]) -> T:
        lock = self._locks[key]
        if self.is_fresh(key) or (key in self._data and lock.locked()):
            return self._data[key][1]
        async with lock:
            if self.is_fresh(key):
                return self._data[key][1]
            try:
                value, ttl = await factory(), self.ttl
            except SourceUnavailable as exc:
                value, ttl = self._data.get(key, (0, []))[1], exc.retry_after
            self._data[key] = (time.monotonic() + ttl, value)
            return value

    def read_again_in(self, key: str, seconds: float) -> None:
        """For a value worth showing, and not for long: meanwhile it is given as it is."""
        if entry := self._data.get(key):
            self._data[key] = (min(entry[0], time.monotonic() + seconds), entry[1])

    def invalidate(self, key: str | None = None) -> None:
        if key is None:
            self._data.clear()
        else:
            self._data.pop(key, None)


def cached_tmdb_list(ttl_seconds: float = 900):
    """
    Decorator for async functions shaped as ``fn(db, *args, **kwargs)``.

    The first positional argument (the DB session) is excluded from the
    cache key — only the remaining args/kwargs and the function's qualified
    name contribute. Each decorated function gets its own isolated cache.

    The session's connection is released before the function runs, which must
    not query through it: it may fetch two halves of a list at once.

    Typical use: TMDB list endpoints where the output depends on page /
    provider_id / media_type but not on the calling user or session.
    """
    def deco(fn: Callable[..., Awaitable[Any]]):
        cache = TTLCache(ttl_seconds)
        name = getattr(fn, "__qualname__", fn.__name__)

        @wraps(fn)
        async def wrapper(db, *args, **kwargs):
            parts = [name, *(repr(a) for a in args)]
            for k in sorted(kwargs.keys()):
                parts.append(f"{k}={kwargs[k]!r}")
            key = "|".join(parts)

            async def factory():
                return await fn(db, *args, **kwargs)

            if not cache.is_fresh(key):
                await release_connection(db)
            return await cache.get_or_set(key, factory)

        wrapper._cache = cache  # exposed for tests / manual invalidation
        return wrapper

    return deco

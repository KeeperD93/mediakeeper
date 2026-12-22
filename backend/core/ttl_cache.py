"""
Async-safe in-memory TTL cache.

Intended for short-lived caching of expensive, server-global read paths
(e.g. TMDB list endpoints) where staleness of a few minutes is acceptable.

Key design points:
  - Per-instance TTL, one instance per logical dataset.
  - Lock is only taken on miss, so hot reads stay lock-free.
  - A value computed while ``invalidate`` runs is returned but not kept: it
    may have been read before the change the caller is invalidating for.
  - The decorator variant ignores the first positional argument (assumed
    to be the DB session) when building the cache key, so sessions from
    different requests don't fragment the cache.
"""
import asyncio
import time
from functools import wraps
from typing import Any, Awaitable, Callable


class TTLCache:
    def __init__(self, ttl_seconds: float):
        self.ttl = float(ttl_seconds)
        self._data: dict[str, tuple[float, Any]] = {}
        self._lock = asyncio.Lock()
        self._generation = 0

    async def get_or_set(
        self, key: str, factory: Callable[[], Awaitable[Any]],
    ) -> Any:
        now = time.monotonic()
        entry = self._data.get(key)
        if entry is not None and (now - entry[0]) < self.ttl:
            return entry[1]
        async with self._lock:
            entry = self._data.get(key)
            if entry is not None and (time.monotonic() - entry[0]) < self.ttl:
                return entry[1]
            generation = self._generation
            value = await factory()
            if generation == self._generation:
                self._data[key] = (time.monotonic(), value)
            return value

    def invalidate(self, key: str | None = None) -> None:
        self._generation += 1
        if key is None:
            self._data.clear()
        else:
            self._data.pop(key, None)


_list_caches: list[TTLCache] = []


def clear_tmdb_lists() -> None:
    """Empty the cache of every ``cached_tmdb_list`` function: what they filtered
    out before storing has changed."""
    for cache in _list_caches:
        cache.invalidate()


def cached_tmdb_list(ttl_seconds: float = 900):
    """
    Decorator for async functions shaped as ``fn(db, *args, **kwargs)``.

    The first positional argument (the DB session) is excluded from the
    cache key — only the remaining args/kwargs and the function's qualified
    name contribute. Each decorated function gets its own isolated cache.

    Typical use: TMDB list endpoints where the output depends on page /
    provider_id / media_type but not on the calling user or session.
    """
    def deco(fn: Callable[..., Awaitable[Any]]):
        cache = TTLCache(ttl_seconds)
        _list_caches.append(cache)
        name = getattr(fn, "__qualname__", fn.__name__)

        @wraps(fn)
        async def wrapper(db, *args, **kwargs):
            parts = [name, *(repr(a) for a in args)]
            for k in sorted(kwargs.keys()):
                parts.append(f"{k}={kwargs[k]!r}")
            key = "|".join(parts)

            async def factory():
                return await fn(db, *args, **kwargs)

            return await cache.get_or_set(key, factory)

        wrapper._cache = cache  # exposed for tests / manual invalidation
        return wrapper

    return deco

"""The in-memory cache behind the TMDB lists: what an invalidation must never leave behind."""
import asyncio
from types import SimpleNamespace

import pytest

from core.ttl_cache import TTLCache, cached_tmdb_list, clear_tmdb_lists

pytestmark = pytest.mark.asyncio


async def test_a_value_is_computed_once_then_served_from_memory():
    cache, calls = TTLCache(60), []

    async def compute():
        calls.append(1)
        return len(calls)

    assert [await cache.get_or_set("k", compute) for _ in range(3)] == [1, 1, 1]
    cache.invalidate()
    assert await cache.get_or_set("k", compute) == 2


@pytest.mark.parametrize("key", [None, "k"])
async def test_a_value_computed_across_an_invalidation_is_returned_but_not_kept(key):
    cache = TTLCache(60)
    reading, release = asyncio.Event(), asyncio.Event()

    async def read_before_the_change():
        reading.set()
        await release.wait()
        return "old"

    async def read_after_the_change():
        return "new"

    in_flight = asyncio.create_task(cache.get_or_set("k", read_before_the_change))
    await asyncio.wait_for(reading.wait(), timeout=5)
    cache.invalidate(key)
    release.set()

    assert await in_flight == "old"
    assert await cache.get_or_set("k", read_after_the_change) == "new"


async def test_clearing_the_lists_reaches_every_decorated_function():
    calls = []

    @cached_tmdb_list(60)
    async def first(_db):
        calls.append("first")

    @cached_tmdb_list(6 * 60 * 60)
    async def second(_db):
        calls.append("second")

    for _ in range(2):
        await first(None)
        await second(None)
    clear_tmdb_lists()
    await first(None)
    await second(None)

    assert calls == ["first", "second", "first", "second"]


@pytest.fixture
def clock(monkeypatch):
    """The cache's clock, moved by hand."""
    now = [1000.0]
    monkeypatch.setattr("core.ttl_cache.time", SimpleNamespace(monotonic=lambda: now[0]))
    return now


async def test_a_list_left_empty_by_a_failure_is_asked_again_after_a_minute(clock):
    answers = [[], ["Test Movie"]]

    @cached_tmdb_list(6 * 60 * 60)
    async def awards(_db):
        return answers.pop(0)

    assert await awards(None) == []
    clock[0] += 59
    assert await awards(None) == []  # an outage does not turn every visit into a call
    clock[0] += 2
    assert await awards(None) == ["Test Movie"]
    clock[0] += 6 * 60 * 60 - 1
    assert await awards(None) == ["Test Movie"]


async def test_an_empty_value_lives_as_long_as_any_other_by_default(clock):
    cache, calls = TTLCache(600), []

    async def nothing():
        calls.append(1)
        return frozenset()

    await cache.get_or_set("k", nothing)
    clock[0] += 599
    await cache.get_or_set("k", nothing)
    assert len(calls) == 1
    clock[0] += 2
    await cache.get_or_set("k", nothing)
    assert len(calls) == 2

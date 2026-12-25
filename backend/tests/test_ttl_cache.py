"""The in-memory cache behind the TMDB lists: what a visitor gets when TMDB fails or is slow."""
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from core.ttl_cache import (
    SourceNotSet,
    SourceUnavailable,
    TTLCache,
    cached_tmdb_list,
)

pytestmark = pytest.mark.asyncio

SIX_HOURS = 6 * 60 * 60
FIVE_MINUTES = 5 * 60


@pytest.fixture
def clock(monkeypatch):
    """The cache's clock, moved by hand."""
    now = [1000.0]
    monkeypatch.setattr("core.ttl_cache.time", SimpleNamespace(monotonic=lambda: now[0]))
    return now


class Source:
    """A list function whose answers are set by the test: a list, or None for a failure."""

    def __init__(self):
        self.answer: list | None = ["Test Movie"]
        self.calls = 0

    async def __call__(self) -> list:
        self.calls += 1
        if self.answer is None:
            raise SourceUnavailable("down")
        return self.answer


async def test_a_value_is_computed_once_then_served_from_memory(clock):
    cache, source = TTLCache(SIX_HOURS), Source()

    for _ in range(3):
        assert await cache.get_or_set("k", source) == ["Test Movie"]
    clock[0] += SIX_HOURS - 1
    await cache.get_or_set("k", source)
    assert source.calls == 1
    clock[0] += 1
    await cache.get_or_set("k", source)
    assert source.calls == 2


async def test_a_list_empty_for_good_is_kept_like_any_other(clock):
    cache, source = TTLCache(SIX_HOURS), Source()
    source.answer = []

    await cache.get_or_set("k", source)
    clock[0] += SIX_HOURS - 1
    assert await cache.get_or_set("k", source) == []
    assert source.calls == 1


async def test_the_last_good_list_outlives_an_outage(clock):
    cache, source = TTLCache(900), Source()
    await cache.get_or_set("k", source)
    source.answer = None

    for _ in range(24):  # two hours down
        clock[0] += 900 if source.calls == 1 else FIVE_MINUTES
        assert await cache.get_or_set("k", source) == ["Test Movie"]
        assert await cache.get_or_set("k", source) == ["Test Movie"]
    assert source.calls == 1 + 24

    source.answer = ["Test Movie 2"]
    clock[0] += FIVE_MINUTES
    assert await cache.get_or_set("k", source) == ["Test Movie 2"]


async def test_with_nothing_to_show_the_source_is_asked_every_five_minutes(clock):
    cache, source = TTLCache(SIX_HOURS), Source()
    source.answer = None

    assert await cache.get_or_set("k", source) == []
    clock[0] += FIVE_MINUTES - 1
    assert await cache.get_or_set("k", source) == []
    assert source.calls == 1

    source.answer = ["Test Movie"]
    clock[0] += 1
    assert await cache.get_or_set("k", source) == ["Test Movie"]


async def test_only_one_visitor_waits_for_a_slow_source(clock):
    """The others get the last good list; with none, they share the one answer."""
    cache, source = TTLCache(900), Source()
    release = asyncio.Event()

    async def slow():
        await release.wait()
        return await source()

    first_ever = [asyncio.create_task(cache.get_or_set("k", slow)) for _ in range(3)]
    await asyncio.sleep(0)
    release.set()
    assert await asyncio.gather(*first_ever) == [["Test Movie"]] * 3
    assert source.calls == 1

    release.clear()
    clock[0] += 900
    source.answer = ["Test Movie 2"]
    refreshing = asyncio.create_task(cache.get_or_set("k", slow))
    await asyncio.sleep(0)
    others = await asyncio.wait_for(cache.get_or_set("k", slow), timeout=5)
    release.set()
    assert others == ["Test Movie"]
    assert await refreshing == ["Test Movie 2"]


async def test_a_source_that_lacks_its_setting_is_asked_each_time(clock):
    cache = TTLCache(SIX_HOURS)
    source = AsyncMock(side_effect=[SourceNotSet("key"), SourceNotSet("key"), ["Test Movie"]])

    assert [await cache.get_or_set("k", source) for _ in range(4)] == [[], [], ["Test Movie"], ["Test Movie"]]
    assert source.await_count == 3


async def test_a_slow_page_does_not_hold_the_others():
    cache, never = TTLCache(900), asyncio.Event()
    stuck = asyncio.create_task(cache.get_or_set("page 1", never.wait))
    await asyncio.sleep(0)

    assert await asyncio.wait_for(cache.get_or_set("page 2", Source()), timeout=5) == ["Test Movie"]
    stuck.cancel()


async def test_the_connection_is_given_back_before_the_source_is_asked():
    db = AsyncMock()

    @cached_tmdb_list(900)
    async def trending(_db):
        db.commit.assert_awaited_once()
        return ["Test Movie"]

    assert await trending(db) == ["Test Movie"]
    assert await trending(db) == ["Test Movie"]
    db.commit.assert_awaited_once()  # nothing to give back when the memory answers

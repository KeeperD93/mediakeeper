"""The Top 20 is read once for everybody who comes meanwhile, and a service that says nothing does not hold it back."""
import asyncio
import time
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from api.portal import top20
from models.playback_stats import PlaybackSession
from tests._portal_profile_helpers import PORTAL_COOKIE, make_portal_user, portal_token

FILMS = 20
SOURCE = {"source": "emby", "url": "http://media.test", "api_key": "k"}


@pytest.fixture
async def watched(client, db_session, monkeypatch):
    """Twenty films and a few series watched this month, by a library that answers and knows their numbers."""
    await make_portal_user(db_session, username="alice")
    client.cookies.set(PORTAL_COOKIE, portal_token("alice"))
    now = datetime.now(UTC)

    def play(key: str, user_id: str = "emby-alice", **what) -> PlaybackSession:
        return PlaybackSession(
            session_key=key, user_id=user_id, user_name="alice", item_id=key, started_at=now, ended_at=now,
            duration_ticks=60_000_000_000, position_ticks=60_000_000_000, **what,
        )

    db_session.add_all(play(str(n), item_name=f"Test Movie {n}", item_type="Movie") for n in range(1, FILMS + 1))
    await db_session.commit()

    async def library(_url, params, **_):
        items = [{"Id": one, "ProviderIds": {"Tmdb": one}} for one in params.get("Ids", "").split(",") if one]
        return SimpleNamespace(status_code=200, json=lambda: {"Items": items})

    monkeypatch.setattr(top20, "get_active_media_source", AsyncMock(return_value=SOURCE))
    monkeypatch.setattr(top20, "get_emby_server_id", AsyncMock(return_value="server"))
    monkeypatch.setattr(top20, "get_internal_client", lambda: SimpleNamespace(get=library))
    monkeypatch.setattr(top20, "localize_emby_items", AsyncMock(side_effect=lambda _db, items, _locale: items))
    return play


async def test_ten_members_at_once_ask_about_each_title_once(client, watched, monkeypatch):
    asked = []

    async def meta(tmdb_id, _kind, _db):
        asked.append(tmdb_id)
        await asyncio.sleep(0.001)
        return {"runtime": 90, "year": "2019"}

    monkeypatch.setattr(top20, "get_meta_cached", meta)
    async with asyncio.timeout(30):
        answers = await asyncio.gather(*(client.get("/api/portal/top20") for _ in range(10)))

    assert [answer.status_code for answer in answers] == [200] * 10
    assert all([item["runtime"] for item in answer.json()["items"]] == [90] * FILMS for answer in answers)
    assert sorted(asked) == list(range(1, FILMS + 1))


async def test_a_silent_tmdb_leaves_the_row_without_its_lengths(client, watched, monkeypatch):
    asked = []

    async def silent(tmdb_id, _kind, _db):
        asked.append(tmdb_id)
        await asyncio.sleep(0.05)
        return {}

    monkeypatch.setattr(top20, "_ASKING_SECONDS", 0.06, raising=False)
    monkeypatch.setattr(top20, "get_meta_cached", silent)
    answer = await client.get("/api/portal/top20")
    assert len(answer.json()["items"]) == FILMS
    assert 1 <= len(asked) <= 3


@pytest.fixture
async def series(db_session, watched) -> None:
    """More of them than are asked about in the time of these tests, and watched by more people than the films."""
    db_session.add_all(
        watched(f"episode-{n}-{who}", who, item_name="Pilot", series_name=f"Test Series {n}", item_type="Episode")
        for n in range(FILMS) for who in ("emby-alice", "emby-bob")
    )
    await db_session.commit()


async def test_a_slow_media_server_gives_the_posters_it_had_no_time_for_at_the_next_reading(client, series, monkeypatch):
    """The row went on for ten minutes with series that had neither poster nor page."""
    asked = []

    async def slow(_url, params, **_):
        if "SearchTerm" in params:
            asked.append(params["SearchTerm"])
            await asyncio.sleep(0.05)
            return SimpleNamespace(status_code=200, json=lambda: {"Items": [{"Id": f"id-{params['SearchTerm']}"}]})
        return SimpleNamespace(status_code=200, json=lambda: {"Items": []})

    monkeypatch.setattr(top20, "_ASKING_SECONDS", 0.06)
    monkeypatch.setattr(top20, "_CUT_SHORT_SECONDS", 0)
    monkeypatch.setattr(top20, "get_internal_client", lambda: SimpleNamespace(get=slow))
    monkeypatch.setattr(top20, "get_meta_cached", AsyncMock(return_value={}))

    async def without_poster() -> int:
        items = (await client.get("/api/portal/top20")).json()["items"]
        return sum(not item["poster_url"] for item in items)

    left = [await without_poster() for _ in range(6)]
    assert left[0] > 0 and left[-1] == 0
    assert sorted(asked) == sorted(f"Test Series {n}" for n in range(FILMS))  # each of them once
    monkeypatch.setattr(top20, "get_internal_client", lambda: pytest.fail("the whole row is kept"))
    assert await without_poster() == 0


async def test_a_silent_media_server_leaves_the_row_without_its_series_posters(client, series, monkeypatch):
    asked = []

    async def silent(_url, params, **_):
        asked.append(params)
        await asyncio.sleep(0.05)
        raise TimeoutError

    monkeypatch.setattr(top20, "_ASKING_SECONDS", 0.06, raising=False)
    monkeypatch.setattr(top20, "get_internal_client", lambda: SimpleNamespace(get=silent))
    monkeypatch.setattr(top20, "get_meta_cached", AsyncMock(return_value={}))
    started = time.perf_counter()
    answer = await client.get("/api/portal/top20")
    assert len(answer.json()["items"]) == FILMS
    assert len([one for one in asked if "SearchTerm" in one]) < FILMS
    assert time.perf_counter() - started < 5

"""While a full recalculation is awaited, TMDB is asked about every title somebody watched: thousands of questions, that
no task of the scheduler waits for."""
import asyncio
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from constants.full_recalc import RECALC_AWAITED_KEY
from models.playback_stats import PlaybackSession
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from services import background_tasks
from services.background_tasks import BackgroundTaskManager
from services.portal.emby_index import (
    _enrich,
    _sync,
    ask_about_all_watched,
)
from services.scheduler import TASK_DEFINITIONS, Scheduler
from services.settings import set_setting
from tests._emby_index_helpers import upsert as _upsert_index
from tests._empty_schema import empty_schema
from tests._postgres_database import needs_postgres, somebody_waits

pytestmark = pytest.mark.asyncio
WAIT_SECONDS = 30
IN_A_SCAN = 2
WATCHED = 7


@pytest.fixture
def asked(monkeypatch) -> list[str]:
    """The questions TMDB answers. No media server lists anything."""
    questions: list[str] = []

    async def tmdb(url, **_kwargs):
        questions.append(url.split("/3/")[1])
        await asyncio.sleep(0)
        return SimpleNamespace(status_code=200, json=lambda: {"original_language": "fr"})

    nothing = SimpleNamespace(status_code=200, json=lambda: {"Items": [], "TotalRecordCount": 0})
    monkeypatch.setattr(_enrich, "get_external_client", lambda: SimpleNamespace(get=AsyncMock(side_effect=tmdb)))
    monkeypatch.setattr(_sync, "get_internal_client", lambda: SimpleNamespace(get=AsyncMock(return_value=nothing)))
    monkeypatch.setattr(_sync, "get_active_media_source", AsyncMock(
        return_value={"source": "emby", "url": "http://emby.test", "api_key": "k"},
    ))
    monkeypatch.setattr(_sync, "_get_tmdb_key", AsyncMock(return_value="key"))
    for module in (_sync, _enrich):
        monkeypatch.setattr(module, "MAX_TMDB_FETCHES_PER_SYNC", IN_A_SCAN)
    return questions


def _film(n: int, **fields) -> EmbyTmdbIndex:
    return EmbyTmdbIndex(emby_item_id=f"film-{n}", tmdb_id=n, media_type="movie", title="Test Movie", **fields)


async def test_serving_the_requests_waits_for_no_more_than_a_usual_scan(workspace_tmp_path, asked, monkeypatch):
    path = workspace_tmp_path / "scheduler.sqlite"
    path.write_bytes(empty_schema())
    engine = create_async_engine(f"sqlite+aiosqlite:///{path.as_posix()}")
    async with AsyncSession(engine) as db:
        db.add_all(_film(n) for n in range(WATCHED))
        db.add_all(PlaybackSession(
            session_key=f"play-{n}", user_id="u1", user_name="alice", item_id=f"film-{n}", item_name="Test Movie", item_type="Movie",
        ) for n in range(WATCHED))
        await db.commit()
        await set_setting(db, RECALC_AWAITED_KEY, datetime.now(UTC).isoformat())
    asked_before = []

    async def serve_the_requests(_db):
        asked_before.append(len(asked))

    monkeypatch.setitem(TASK_DEFINITIONS, "fulfill_requests", {**TASK_DEFINITIONS["fulfill_requests"], "handler": serve_the_requests})
    scheduler = Scheduler(engine)
    async with asyncio.timeout(WAIT_SECONDS):
        scan = asyncio.create_task(scheduler._run_task("emby_full_scan"))
        await asyncio.sleep(0)
        await scheduler._run_task("fulfill_requests")
        await scan
    assert asked_before == [IN_A_SCAN]

    async with AsyncSession(engine) as db:
        await ask_about_all_watched(db)
    assert sorted(asked) == [f"movie/{n}" for n in range(WATCHED)]
    await engine.dispose()


async def test_the_series_without_a_number_are_looked_for_before_the_lists(db_session, asked, monkeypatch):
    """A list is asked for by number. Once begun, the search goes on after the recalculation: it says so itself."""
    monkeypatch.setattr(_sync, "name_gone_series", AsyncMock(side_effect=lambda _db: asked.append("names")))
    monkeypatch.setattr(_sync, "outline_gone_series", AsyncMock(side_effect=lambda _db, calls: asked.append(f"lists, {calls}")))
    db_session.add_all([_film(1), PlaybackSession(
        session_key="play-1", user_id="u1", user_name="alice", item_id="film-1", item_name="Test Movie", item_type="Movie",
    )])
    await db_session.commit()
    await ask_about_all_watched(db_session)
    assert asked == ["names"]

    await set_setting(db_session, RECALC_AWAITED_KEY, datetime.now(UTC).isoformat())
    await ask_about_all_watched(db_session)
    assert asked[1:] == ["movie/1", "names", "lists, inf"]


@needs_postgres
async def test_a_scan_that_writes_the_same_titles_in_another_order_stops_nobody(db_session, asked):
    """The loop and a scan run at the same time. Each held a title the other wanted, and the database killed one of them."""
    db_session.add_all([_film(1, original_language="en"), _film(2)])  # asked about in the other order
    await db_session.commit()
    async with asyncio.timeout(WAIT_SECONDS), AsyncSession(db_session.bind, expire_on_commit=False) as scan:
        await _upsert_index(scan, "film-1", 1, "movie", "Test Movie, renamed")
        await scan.flush()
        asking = asyncio.create_task(_enrich.enrich_index(db_session, "key"))
        await somebody_waits(db_session.bind)
        await _upsert_index(scan, "film-2", 2, "movie", "Test Movie, renamed")
        await scan.commit()
        assert (await asking)["enriched"] == 2
        known = (await scan.execute(select(EmbyTmdbIndex.title, EmbyTmdbIndex.original_language))).all()
    assert asked == ["movie/2", "movie/1"]
    assert known == [("Test Movie, renamed", "fr")] * 2


async def test_the_loop_goes_on_every_hour_whatever_happens():
    waits, ask = [], AsyncMock(side_effect=[ConnectionError("Test database gone"), None])

    async def sleep(seconds):
        waits.append(seconds)
        if len(waits) == 3:
            raise asyncio.CancelledError

    with patch.object(background_tasks, "AsyncSession"), patch.object(background_tasks, "ask_about_all_watched", ask), patch.object(
        background_tasks.asyncio, "sleep", sleep,
    ), pytest.raises(asyncio.CancelledError):
        await BackgroundTaskManager(AsyncMock())._periodic_watched_titles()
    assert waits[1:] == [3600, 3600]
    assert ask.await_count == 2


async def test_the_loop_starts_with_the_others(monkeypatch):
    manager, loops = BackgroundTaskManager(AsyncMock()), {}

    def supervised(name, loop):
        loops[name] = loop
        return asyncio.sleep(0)

    monkeypatch.setattr(manager, "_supervised", supervised)
    monkeypatch.setattr(background_tasks, "fetch_and_store_emby_logs", AsyncMock())
    with patch.object(background_tasks, "AsyncSession"):
        await manager.start()
        await manager.stop()
    assert loops["watched_titles"] == manager._periodic_watched_titles

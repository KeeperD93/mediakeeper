"""A play keeps its library's own id, so a rename never loses its history.

Renaming a library in the media server rewrites its name in place. The name on
a play then stops matching, which is why the id is kept beside it: on the play
as the collector records it, on the title counted as watched, and on the rows
the repair task replays.
"""
from datetime import UTC, datetime
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select

from models.playback_stats import (
    LibraryCache,
    PlaybackCompletion,
    PlaybackSession,
)
from services.stats_aggregator.libraries import repair_library_names
from services.stats_collector._cache import _item_lib_cache
from services.stats_collector._completions import record_completions
from tests._stats_library_helpers import _session

SOURCE = "services.stats_aggregator.libraries._repair.get_active_media_source"
ADMIN_ID = "services.stats_collector._emby_admin_user_id"
ANCESTORS = "services.stats_collector._fetch_ancestors"
EMBY = {"source": "emby", "url": "http://emby", "api_key": "k"}

pytestmark = pytest.mark.asyncio


@pytest.fixture(autouse=True)
def _clear_lib_cache():
    """The resolver's in-memory cache is module-global — isolate every test."""
    _item_lib_cache.clear()
    yield
    _item_lib_cache.clear()


async def _finished_play(db, *, name: str | None, lib_id: str | None) -> PlaybackSession:
    """A play of a title watched to its end, filed under ``name`` / ``lib_id``."""
    row = _session("k1", "MOVIE-1", name)
    row.library_id = lib_id
    row.duration_ticks = 72_000_000_000  # 2 hours in Emby ticks
    row.position_ticks = 72_000_000_000
    row.watched_seconds = 7200
    row.exclusive_seconds = 7200
    row.measured = True
    row.started_at = datetime(2026, 12, 20, 20, 0, tzinfo=UTC)
    row.last_seen_at = datetime(2026, 12, 20, 22, 0, tzinfo=UTC)
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return row


async def test_a_completion_copies_the_library_id_of_its_play(db_session):
    row = await _finished_play(db_session, name="Films", lib_id="lib-films")

    recorded = await record_completions(db_session, [row], datetime.now(UTC))
    await db_session.commit()

    assert len(recorded) == 1
    done = (await db_session.execute(select(PlaybackCompletion))).scalar_one()
    assert (done.library_name, done.library_id) == ("Films", "lib-films")


async def test_the_repair_stamps_the_id_of_the_library_it_resolves(db_session):
    db_session.add(LibraryCache(lib_id="1", name="Movies", collection_type="movies"))
    db_session.add(_session("k2", "i2", "Sub-folder"))  # a folder: asked again
    await db_session.commit()

    with patch(SOURCE, AsyncMock(return_value=EMBY)), \
            patch(ADMIN_ID, AsyncMock(return_value="admin-1")), \
            patch(ANCESTORS, AsyncMock(return_value=[
                {"Type": "CollectionFolder", "Name": "Movies", "Id": "1"},
            ])):
        result = await repair_library_names(db_session)

    assert result["migrated"] == 1
    row = (await db_session.execute(
        select(PlaybackSession).where(PlaybackSession.session_key == "k2")
    )).scalar_one()
    assert (row.library_name, row.library_id) == ("Movies", "1")


async def test_the_repair_keeps_the_library_a_play_was_made_in(db_session):
    """Made again since, under another name: an XP bonus can have been limited to the former one."""
    db_session.add(LibraryCache(lib_id="1", name="Movies", collection_type="movies"))
    play = _session("k2", "i2", "Old movies")
    play.library_id = "before"
    db_session.add(play)
    await db_session.commit()

    with patch(SOURCE, AsyncMock(return_value=EMBY)), \
            patch(ADMIN_ID, AsyncMock(return_value="admin-1")), \
            patch(ANCESTORS, AsyncMock(return_value=[
                {"Type": "CollectionFolder", "Name": "Movies", "Id": "1"},
            ])):
        await repair_library_names(db_session)

    stored = (await db_session.execute(select(PlaybackSession.library_name, PlaybackSession.library_id))).one()
    assert tuple(stored) == ("Movies", "before")


async def test_the_repair_realigns_a_completion_on_its_play(db_session):
    """The title counted as watched kept a name a rename has moved since; it
    heals from its own play rather than from another call to the media server."""
    db_session.add(LibraryCache(lib_id="lib-films", name="Films", collection_type="movies"))
    play = await _finished_play(db_session, name="Films", lib_id="lib-films")
    db_session.add(PlaybackCompletion(
        session_id=play.id, user_id=play.user_id, user_name=play.user_name,
        item_id=play.item_id, item_type=play.item_type, item_name=play.item_name,
        library_name="Cinema",  # the library's former name
        runtime_seconds=7200, watched_seconds=7200, exclusive_seconds=7200,
        completed_at=datetime.now(UTC), source="live",
    ))
    await db_session.commit()

    with patch(SOURCE, AsyncMock(return_value=EMBY)), \
            patch(ADMIN_ID, AsyncMock(return_value="admin-1")), \
            patch(ANCESTORS, AsyncMock(return_value=[])) as fetch:
        result = await repair_library_names(db_session)

    assert result["completions_aligned"] == 1
    fetch.assert_not_awaited()  # the play was already on a real library
    done = (await db_session.execute(select(PlaybackCompletion))).scalar_one()
    assert (done.library_name, done.library_id) == ("Films", "lib-films")


async def test_the_repair_leaves_an_aligned_completion_alone(db_session):
    db_session.add(LibraryCache(lib_id="lib-films", name="Films", collection_type="movies"))
    play = await _finished_play(db_session, name="Films", lib_id="lib-films")
    db_session.add(PlaybackCompletion(
        session_id=play.id, user_id=play.user_id, user_name=play.user_name,
        item_id=play.item_id, item_type=play.item_type, item_name=play.item_name,
        library_name="Films", library_id="lib-films",
        runtime_seconds=7200, watched_seconds=7200, exclusive_seconds=7200,
        completed_at=datetime.now(UTC), source="live",
    ))
    await db_session.commit()

    with patch(SOURCE, AsyncMock(return_value=EMBY)), \
            patch(ADMIN_ID, AsyncMock(return_value="admin-1")), \
            patch(ANCESTORS, AsyncMock(return_value=[])):
        result = await repair_library_names(db_session)

    assert result["completions_aligned"] == 0

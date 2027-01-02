"""An import of a history sent again while the first is still at work, or undone meanwhile, on a real PostgreSQL."""
import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import event, func, select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from models.playback_stats import PlaybackSession
from services.stats_import import (
    _orchestrator,
    import_jellystats_backup,
    purge_jellystats_import,
)
from tests._postgres_database import needs_postgres, somebody_waits

START = datetime(2026, 3, 7, 20, 0, tzinfo=UTC)
# More than the lines written together, so that some are refused while others are still to read.
MANY = 1200


def _backup(count: int = MANY, **odd) -> dict:
    """As many plays, one a day for whoever reads the dates, the first of them with what is asked."""
    plays = [
        {
            "Id": f"uuid-{n}", "UserId": "EMBY-1", "UserName": "alice", "NowPlayingItemId": "MOVIE-1", "NowPlayingItemName": "Test Movie",
            "PlaybackDuration": "3600", "ActivityDateInserted": (START - timedelta(days=n)).isoformat(), "MediaStreams": [{"Type": "Video"}],
        }
        for n in range(count)
    ]
    plays[0].update(odd)
    return {"jf_playback_activity": plays}


async def _plays(db) -> int:
    return await db.scalar(select(func.count(PlaybackSession.id)))


@pytest.fixture
def while_one_waits(db_session, monkeypatch):
    """An import held at its last step, its plays written, until the other call waits for it. What both answer."""
    async def run(other):
        reached = asyncio.Event()
        last_step = _orchestrator._enrich_usernames

        async def held(*args):
            if not reached.is_set():
                reached.set()
                await somebody_waits(db_session.bind)
            await last_step(*args)

        monkeypatch.setattr(_orchestrator, "_enrich_usernames", held)

        async def second():
            await reached.wait()
            async with AsyncSession(db_session.bind) as session:
                return await other(session)

        async with asyncio.timeout(30), AsyncSession(db_session.bind) as session:
            return await asyncio.gather(import_jellystats_backup(session, _backup()), second())
    return run


@needs_postgres
async def test_the_same_history_sent_twice_arrives_once_and_the_second_says_so(db_session, while_one_waits):
    first, second = await while_one_waits(lambda db: import_jellystats_backup(db, _backup()))
    assert (first["playback_imported"], first["playback_errors"]) == (MANY, 0)
    assert (second["playback_imported"], second["playback_skipped"], second["playback_errors"]) == (0, MANY, 0)
    assert await _plays(db_session) == MANY


@needs_postgres
async def test_an_import_undone_while_it_works_leaves_nothing(db_session, while_one_waits):
    _, purged = await while_one_waits(purge_jellystats_import)
    assert purged["total_purged"] == MANY
    assert await _plays(db_session) == 0


@needs_postgres
async def test_lines_the_database_refuses_stop_the_import_at_once(db_session):
    """They were sent again whole with each line that followed: minutes, and nobody answered meanwhile."""
    refused = []
    event.listen(db_session.bind.sync_engine, "handle_error", lambda context: refused.append(context))
    with pytest.raises(DBAPIError):
        await import_jellystats_backup(db_session, _backup(Id="x" * 300))
    await db_session.rollback()
    assert len(refused) == 1
    assert await _plays(db_session) == 0


async def test_numbers_nobody_can_hold_cost_no_play(db_session):
    report = await import_jellystats_backup(db_session, _backup(
        3, SeriesName="Test Series", NowPlayingItemName=f"Test Series - S{'9' * 12}E{'9' * 12} - Pilot",
        PlaybackDuration="9" * 13, MediaStreams=[{"Type": "Video", "BitRate": 10**12}],
    ) | {"jf_playback_reporting_plugin_data": [
        {"rowid": 1, "UserId": "EMBY-1", "ItemType": "Movie", "ItemName": "Test Movie", "PlayDuration": "9" * 13, "DateCreated": "2020-01-01"},
    ]})
    assert (report["playback_imported"], report["playback_errors"], report["plugin_imported"], report["plugin_errors"]) == (3, 0, 1, 0)
    db_session.expire_all()
    row = await db_session.scalar(select(PlaybackSession).where(PlaybackSession.session_key == "js_uuid-0"))
    assert (row.season_number, row.episode_number, row.bitrate) == (None, None, None)

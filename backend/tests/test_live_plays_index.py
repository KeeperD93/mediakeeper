"""The plays in progress are asked for every five seconds: not by reading years of them again."""
from datetime import UTC, datetime, timedelta

from sqlalchemy import event, insert, text

from models.playback_stats import PlaybackSession
from tests._postgres_database import needs_postgres
from tests._watch_measurement_helpers import poll


@needs_postgres
async def test_the_plays_in_progress_are_found_by_their_index(db_session):
    started = datetime(2026, 1, 1, tzinfo=UTC)
    await db_session.execute(insert(PlaybackSession), [
        {
            "session_key": f"play-{n}", "user_id": f"emby-{n % 9}", "user_name": "alice", "item_id": "movie-1", "item_name": "Test Movie",
            "item_type": "Movie", "started_at": started + timedelta(minutes=n), "last_seen_at": started, "is_active": n % 1000 == 0,
        }
        for n in range(5000)
    ])
    await db_session.commit()
    await db_session.execute(text("ANALYZE playback_sessions"))

    asked = []
    event.listen(db_session.bind.sync_engine, "before_cursor_execute", lambda *args: asked.append(args[2]))
    await poll(db_session, started)
    # As the collector writes it: an index whose condition is said otherwise would not be used.
    [live] = {one for one in asked if one.startswith("SELECT") and "FROM playback_sessions" in one and "is_active IS true" in one}
    plan = "\n".join(await db_session.scalars(text(f"EXPLAIN {live}")))
    assert "ix_playback_sessions_live" in plan
    assert "Seq Scan" not in plan

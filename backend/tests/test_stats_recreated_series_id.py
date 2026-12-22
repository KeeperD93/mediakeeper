"""The id of a recreated series, on the plays relinked: never on those of a namesake."""
import pytest
from sqlalchemy import select

from models.playback_stats import PlaybackCompletion, PlaybackSession
from tests._stats_recreated_helpers import _client, _episode, _run
from tests._watch_measurement_helpers import T0


def _play(key: str, item_id: str, season: int, number: int, series_id: str | None) -> PlaybackSession:
    play = _episode(key, item_id, season, number)
    play.series_id = series_id
    return play


async def _series(db, model=PlaybackSession, key=PlaybackSession.session_key) -> dict:
    return dict((await db.execute(select(key, model.series_id))).all())


@pytest.mark.asyncio
async def test_only_the_series_recreated_takes_the_new_id(db_session):
    """Two series of one name: the first one left the server, the second was recreated."""
    plays = [
        _play("gone", "gone-1", 5, 1, "series-gone"),
        _play("relinked", "old-1", 1, 1, "series-old"),
        _play("relinked-unknown", "old-2", 1, 2, None),
        _play("left-behind", "old-9", 1, 9, "series-old"),
        _play("in-doubt", "gone-2", 5, 2, None),
    ]
    db_session.add_all(plays)
    await db_session.flush()
    db_session.add_all([
        PlaybackCompletion(
            session_id=play.id, user_id="u1", user_name="User One", item_id=play.item_id, item_type="Episode",
            item_name=play.session_key, series_name="Test Series", series_id=play.series_id,
            runtime_seconds=1400, watched_seconds=1400, completed_at=T0,
        ) for play in plays
    ])
    await db_session.commit()

    out = await _run(db_session, _client(
        alive=("new-1", "new-2", "series-new"),
        series=({"Id": "series-new", "Name": "Test Series"},),
        episodes=(
            {"Id": "new-1", "ParentIndexNumber": 1, "IndexNumber": 1},
            {"Id": "new-2", "ParentIndexNumber": 1, "IndexNumber": 2},
        ),
        names={"series-new": "Test Series"},
    ), apply=True)

    assert out["applied"] is True
    expected = {
        "gone": "series-gone", "relinked": "series-new", "relinked-unknown": "series-new",
        "left-behind": "series-new", "in-doubt": None,
    }
    assert await _series(db_session) == expected
    assert await _series(db_session, PlaybackCompletion, PlaybackCompletion.item_name) == expected

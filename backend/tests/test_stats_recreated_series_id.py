"""The id of a recreated series, on the plays relinked: never on those of a namesake."""
from collections.abc import Iterable

import pytest
from sqlalchemy import select

from models.playback_stats import PlaybackCompletion, PlaybackSession
from tests._stats_recreated_helpers import _client, _episode, _run
from tests._watch_measurement_helpers import T0


def _play(
    key: str, item_id: str, season: int, number: int, series_id: str | None, **fields: str | None,
) -> PlaybackSession:
    play = _episode(key, item_id, season, number, **fields)
    play.series_id = series_id
    return play


async def _store(db, plays: list[PlaybackSession]) -> None:
    """The plays, each with the title it counts as watched."""
    db.add_all(plays)
    await db.flush()
    db.add_all([
        PlaybackCompletion(
            session_id=play.id, user_id="u1", user_name="User One", item_id=play.item_id, item_type="Episode",
            item_name=play.session_key, series_name=play.series_name, series_id=play.series_id,
            runtime_seconds=1400, watched_seconds=1400, completed_at=T0,
        ) for play in plays
    ])
    await db.commit()


def _recreated(numbers: Iterable[int]):
    """« Test Series » as the server holds it now, under a new id."""
    episodes = [{"Id": f"new-{n}", "ParentIndexNumber": 1, "IndexNumber": n} for n in numbers]
    return _client(
        alive=("series-new", *(episode["Id"] for episode in episodes)),
        series=({"Id": "series-new", "Name": "Test Series"},), episodes=episodes, names={"series-new": "Test Series"},
    )


async def _series(db, model=PlaybackSession, key=PlaybackSession.session_key) -> dict:
    return dict((await db.execute(select(key, model.series_id))).all())


@pytest.mark.asyncio
async def test_only_the_series_recreated_takes_the_new_id(db_session):
    """Two series of one name: the first one left the server, the second was recreated."""
    await _store(db_session, [
        _play("gone", "gone-1", 5, 1, "series-gone"),
        _play("relinked", "old-1", 1, 1, "series-old"),
        _play("relinked-unknown", "old-2", 1, 2, None),
        _play("relinked-too", "old-3", 1, 3, "series-old", series_name="Test-Series"),
        _play("left-behind", "old-9", 1, 9, "series-old"),
        _play("in-doubt", "gone-2", 5, 2, None),
    ])

    out = await _run(db_session, _recreated((1, 2, 3)), apply=True)

    assert out["applied"] is True
    expected = {
        "gone": "series-gone", "relinked": "series-new", "relinked-unknown": "series-new",
        "relinked-too": "series-new", "left-behind": "series-new", "in-doubt": None,
    }
    assert await _series(db_session) == expected
    assert await _series(db_session, PlaybackCompletion, PlaybackCompletion.item_name) == expected


@pytest.mark.asyncio
@pytest.mark.parametrize("played", [2, 8])
async def test_one_episode_alike_does_not_carry_the_namesake_off(db_session, played):
    """The first series left the server, the second was recreated: their third episodes bear one title."""
    def title(series: str, number: int) -> str:
        return "Test Wedding" if number == 3 else f"{series} story {number}"

    numbers = range(3, 3 + played)
    await _store(db_session, [
        *(_play(f"gone-{n}", f"gone-{n}", 1, n, "series-gone", title=title("First", n)) for n in numbers),
        *(_play(f"old-{n}", f"old-{n}", 1, n, "series-old", title=title("Second", n)) for n in range(1, 13)),
    ])
    server = _client(
        alive=("series-new",), series=({"Id": "series-new", "Name": "Test Series"},), names={"series-new": "Test Series"},
        episodes=[
            {"Id": f"new-{n}", "ParentIndexNumber": 1, "IndexNumber": n, "Name": title("Second", n)} for n in range(1, 13)
        ],
    )

    out = await _run(db_session, server, apply=True)

    assert out["applied"] is True
    # The third one cannot be told from the other series: it goes, alone.
    expected = {f"gone-{n}": "series-new" if n == 3 else "series-gone" for n in numbers}
    expected |= {f"old-{n}": "series-new" for n in range(1, 13)}
    assert await _series(db_session) == expected
    assert await _series(db_session, PlaybackCompletion, PlaybackCompletion.item_name) == expected


@pytest.mark.asyncio
async def test_the_rest_of_a_series_follows_once_most_of_it_is_back(db_session):
    """A scan of the media server can bring a folder back in several times."""
    await _store(db_session, [_play(f"play-{n}", f"old-{n}", 1, n, "series-old") for n in range(1, 6)])

    await _run(db_session, _recreated((1, 2)), apply=True)
    assert await _series(db_session) == {f"play-{n}": "series-new" if n <= 2 else "series-old" for n in range(1, 6)}

    await _run(db_session, _recreated((1, 2, 3, 4)), apply=True)
    assert set((await _series(db_session)).values()) == {"series-new"}

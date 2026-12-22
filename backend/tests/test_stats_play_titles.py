"""The series of an episode and the length of an imported title, asked to the media server."""
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import func, select

from models.playback_stats import PlaybackCompletion, PlaybackSession
from models.portal.achievement import UserAchievement
from models.portal.xp_ledger import XpLedger
from services.portal._watch_threshold import session_meets_threshold
from services.portal.achievements_utils import _session_duration_seconds
from services.stats_aggregator import play_titles, repair_play_titles
from services.stats_import import import_jellystats_backup
from tests._watch_measurement_helpers import T0, completions, emby_session, poll

EMBY = {"source": "emby", "url": "http://emby.test", "api_key": "k"}
TICK = 10_000_000
HOUR = 3600 * TICK


def _server(items=(), episodes=None, fail_from=None, status=200):
    """A media server holding ``items``, and for each series of ``episodes`` its listing.

    ``fail_from`` is the number of the call it stops answering at.
    """
    held = {item["Id"]: item for item in items}
    asked = []

    async def get(url, params=None, **_kwargs):
        asked.append(url.removeprefix("http://emby.test"))
        if fail_from and len(asked) >= fail_from:
            raise ConnectionError("Test server down")
        if "Ids" in params:
            answer = [held[item_id] for item_id in params["Ids"].split(",") if item_id in held]
        else:
            answer = (episodes or {}).get(url.split("/")[-2], [])
        return SimpleNamespace(status_code=status, json=lambda: {"Items": answer})

    return SimpleNamespace(get=AsyncMock(side_effect=get), asked=asked)


def _episode(key: str, item_id: str, **fields) -> PlaybackSession:
    return PlaybackSession(**{
        "session_key": key, "user_id": "u1", "user_name": "Alice", "item_id": item_id,
        "item_name": "An episode", "item_type": "Episode", "series_name": "Test Series",
        "season_number": 1, "episode_number": 1, "started_at": datetime(2026, 1, 1, 20, tzinfo=UTC), **fields,
    })


def _imported(key: str, item_id: str, seconds: int = 3600, **fields) -> PlaybackSession:
    return _episode(f"js_{key}", item_id, **{
        "item_type": "Movie", "series_name": None, "season_number": None, "episode_number": None,
        "duration_ticks": 0, "position_ticks": seconds * TICK, "watched_seconds": seconds,
        "exclusive_seconds": seconds, **fields,
    })


async def _repair(db, server) -> dict:
    with patch.object(play_titles, "get_active_media_source", AsyncMock(return_value=EMBY)), \
         patch.object(play_titles, "get_internal_client", return_value=server):
        return await repair_play_titles(db)


async def _by_key(db, column) -> dict:
    return dict((await db.execute(select(PlaybackSession.session_key, column))).all())


@pytest.mark.asyncio
async def test_every_episode_learns_its_series_and_its_completion_follows(db_session):
    plays = [_episode(f"k{n}", f"EP-{n}") for n in range(play_titles._BATCH_SIZE + 1)]
    db_session.add_all([*plays, _episode("film", "MOVIE-1", item_type="Movie", series_name=None)])
    await db_session.flush()
    db_session.add(PlaybackCompletion(
        session_id=plays[0].id, user_id="u1", user_name="Alice", item_id="EP-0", item_type="Episode",
        item_name="An episode", runtime_seconds=1200, watched_seconds=1200, completed_at=T0,
    ))
    await db_session.commit()
    server = _server([{"Id": play.item_id, "Type": "Episode", "SeriesId": "SERIES-1"} for play in plays])

    result = await _repair(db_session, server)

    assert result == {"candidates": len(plays), "series": len(plays), "lengths": 0, "calls": 2}
    stored = await _by_key(db_session, PlaybackSession.series_id)
    assert stored.pop("film") is None and set(stored.values()) == {"SERIES-1"}
    assert await db_session.scalar(select(PlaybackCompletion.series_id)) == "SERIES-1"
    # Nothing is left to ask about.
    assert await _repair(db_session, server) == {"candidates": 0, "series": 0, "lengths": 0, "calls": 0}


@pytest.mark.asyncio
async def test_only_an_imported_play_learns_how_long_its_title_lasts(db_session):
    db_session.add_all([
        _imported("film", "MOVIE-1"),
        _imported("opened", "MOVIE-1", seconds=0),
        _imported("song", "SONG-1", item_type="Audio"),
        _imported("collected", "MOVIE-1", session_key="collected"),
        _imported("unknown", "MOVIE-2"),
    ])
    await db_session.commit()
    server = _server([
        {"Id": "MOVIE-1", "Type": "Movie", "RunTimeTicks": 2 * HOUR},
        {"Id": "MOVIE-2", "Type": "Movie"},
        {"Id": "SONG-1", "Type": "Audio", "RunTimeTicks": HOUR},
    ])

    result = await _repair(db_session, server)

    assert (result["candidates"], result["lengths"], result["calls"]) == (2, 1, 1)
    lengths = await _by_key(db_session, PlaybackSession.runtime_ticks)
    assert {key for key, length in lengths.items() if length} == {"js_film"}
    assert lengths["js_film"] == 2 * HOUR


@pytest.mark.asyncio
async def test_a_length_changes_nothing_a_player_sees_or_earns(db_session):
    """No XP, no trophy, no title counted as watched, and the screens still see an imported play."""
    db_session.add(_imported("film", "MOVIE-1", seconds=2 * 3600))
    await db_session.commit()

    await _repair(db_session, _server([{"Id": "MOVIE-1", "Type": "Movie", "RunTimeTicks": 2 * HOUR}]))

    play = (await db_session.execute(select(PlaybackSession))).scalar_one()
    assert play.runtime_ticks == 2 * HOUR
    assert (play.duration_ticks, play.completed_at) == (0, None)
    assert _session_duration_seconds(play) == 2 * 3600
    assert session_meets_threshold(60 * TICK, play.duration_ticks)  # one minute is enough, as before
    for model in (PlaybackCompletion, XpLedger, UserAchievement):
        assert await db_session.scalar(select(func.count()).select_from(model)) == 0


@pytest.mark.asyncio
async def test_an_import_that_names_the_series_finds_its_episode_by_number(db_session):
    """The length of the whole series would make an episode look barely started."""
    db_session.add_all([
        _imported(key, "SERIES-1", item_type="Episode", series_name="Test Series", season_number=1, episode_number=number)
        for key, number in (("first", 1), ("twice", 2), ("unnumbered", None), ("absent", 9))
    ])
    await db_session.commit()
    server = _server(
        [{"Id": "SERIES-1", "Type": "Series", "RunTimeTicks": 50 * HOUR}],
        episodes={"SERIES-1": [
            {"ParentIndexNumber": 1, "IndexNumber": 1, "RunTimeTicks": HOUR},
            {"ParentIndexNumber": 1, "IndexNumber": 2, "RunTimeTicks": HOUR},
            {"ParentIndexNumber": 1, "IndexNumber": 2, "RunTimeTicks": 2 * HOUR},
            {"RunTimeTicks": 3 * HOUR},
        ]},
    )

    result = await _repair(db_session, server)

    assert set((await _by_key(db_session, PlaybackSession.series_id)).values()) == {"SERIES-1"}
    assert await _by_key(db_session, PlaybackSession.runtime_ticks) == {
        "js_first": HOUR, "js_twice": None, "js_unnumbered": None, "js_absent": None,
    }
    assert result["calls"] == 2 and server.asked == ["/Items", "/Shows/SERIES-1/Episodes"]


@pytest.mark.asyncio
async def test_an_episode_gone_from_the_server_follows_the_only_series_of_that_name(db_session):
    db_session.add_all([
        _episode("here", "EP-1"),
        _episode("gone", "EP-2"),
        _episode("gone-for-good", "EP-3", series_name="Test Remake"),
        _episode("old", "EP-4", series_name="Test Remake", series_id="SERIES-8"),
        _episode("new", "EP-5", series_name="Test Remake", series_id="SERIES-9"),
        _episode("nameless", "EP-6", series_name=None),
    ])
    await db_session.commit()

    await _repair(db_session, _server([{"Id": "EP-1", "Type": "Episode", "SeriesId": "SERIES-1"}]))

    assert await _by_key(db_session, PlaybackSession.series_id) == {
        "here": "SERIES-1", "gone": "SERIES-1", "gone-for-good": None,
        "old": "SERIES-8", "new": "SERIES-9", "nameless": None,
    }


@pytest.mark.asyncio
async def test_a_server_that_stops_answering_is_left_alone_and_keeps_what_it_said(db_session, monkeypatch):
    monkeypatch.setattr(play_titles, "_BATCH_SIZE", 1)
    db_session.add_all([_episode(f"k{n}", f"EP-{n}", series_name=f"Test Series {n}") for n in range(5)])
    await db_session.commit()
    held = [{"Id": f"EP-{n}", "Type": "Episode", "SeriesId": f"SERIES-{n}"} for n in range(5)]

    result = await _repair(db_session, _server(held, fail_from=3))

    assert (result["series"], result["calls"]) == (2, 3)
    result = await _repair(db_session, _server(held))
    assert (result["candidates"], result["series"]) == (3, 3)


@pytest.mark.asyncio
async def test_a_server_in_error_stamps_nothing(db_session):
    db_session.add(_episode("k1", "EP-1"))
    await db_session.commit()
    held = [{"Id": "EP-1", "Type": "Episode", "SeriesId": "SERIES-1"}]
    assert (await _repair(db_session, _server(held, status=503)))["series"] == 0


@pytest.mark.asyncio
async def test_without_a_media_server_nothing_is_asked(db_session):
    assert await repair_play_titles(db_session) == {"error": "no_active_media_source"}


@pytest.mark.asyncio
async def test_a_play_keeps_the_series_the_collector_sees(db_session):
    """From its first poll, and on the title counted as watched it becomes."""
    def session(at, position):
        playing = emby_session(at=at, position_s=position, item="EP-1", item_type="Episode", runtime_s=10)
        playing["NowPlayingItem"] |= {"SeriesId": 12345, "SeriesName": "Test Series", "Genres": ["Drama"]}
        return playing

    await poll(db_session, T0, session(T0, 9))

    assert list((await _by_key(db_session, PlaybackSession.series_id)).values()) == ["12345"]
    assert [done.series_id for done in await completions(db_session)] == ["12345"]


@pytest.mark.asyncio
@pytest.mark.parametrize("named", [
    {"Id": "SERIES-1", "Type": "Series"}, {"Id": "EP-2", "Type": "Episode", "SeriesId": "SERIES-1", "RunTimeTicks": HOUR},
])
async def test_an_imported_episode_is_described_whatever_its_entry_names(db_session, named):
    """The series in place of the episode, or the episode itself: the media server settles it."""
    await import_jellystats_backup(db_session, {"jf_playback_activity": [{
        "Id": "1", "UserId": "u1", "UserName": "Alice", "PlaybackDuration": 600,
        "ActivityDateInserted": "2026-01-01T20:00:00Z", "NowPlayingItemId": named["Id"], "EpisodeId": "EP-2",
        "SeriesName": "Test Series", "NowPlayingItemName": "Test Series - S01E02 - An episode",
    }]})
    listing = {"SERIES-1": [{"ParentIndexNumber": 1, "IndexNumber": 2, "RunTimeTicks": HOUR}]}

    await _repair(db_session, _server([named], episodes=listing))

    assert await _by_key(db_session, PlaybackSession.series_id) == {"js_1": "SERIES-1"}
    assert await _by_key(db_session, PlaybackSession.runtime_ticks) == {"js_1": HOUR}

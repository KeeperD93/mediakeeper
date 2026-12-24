"""The series of an episode and the length of an imported title, asked to the media server."""
from unittest.mock import Mock

import pytest
from sqlalchemy import event, func, select

from models.playback_stats import PlaybackCompletion, PlaybackSession
from models.portal.achievement import UserAchievement
from models.portal.xp_ledger import XpLedger
from services.portal._watch_threshold import session_meets_threshold
from services.portal.achievements_utils import _session_duration_seconds
from services.stats_aggregator import _media_server, play_titles, repair_play_titles
from services.stats_import import import_jellystats_backup
from tests._play_titles_helpers import (
    EPISODE,
    HOUR,
    TICK,
    a_known_film,
    a_server,
    an_episode,
    an_import,
    by_key,
    repair,
)
from tests._watch_measurement_helpers import T0, completions, emby_session, poll


@pytest.mark.asyncio
async def test_every_episode_learns_its_series_and_its_completion_follows(db_session):
    plays = [an_episode(f"k{n}", f"EP-{n}") for n in range(_media_server.BATCH_SIZE + 1)]
    db_session.add_all([
        *plays, an_episode("again", "EP-0"), an_episode("film", "MOVIE-1", item_type="Movie", series_name=None),
    ])
    await db_session.flush()
    db_session.add_all([PlaybackCompletion(
        session_id=play.id, user_id="u1", user_name="Alice", item_id=play.item_id, item_type="Episode",
        item_name="An episode", runtime_seconds=1200, watched_seconds=1200, completed_at=T0,
    ) for play in plays[:2]])
    await db_session.commit()
    # The second one is of a series of the same name.
    held = {play.item_id: {"Id": play.item_id, **EPISODE} for play in plays}
    held["EP-1"]["SeriesId"] = "SERIES-2"
    server = a_server(held.values())

    result = await repair(db_session, server)

    assert result == {"missing": len(plays), "asked": len(plays), "series": len(plays), "lengths": 0, "calls": 2}
    stored = await by_key(db_session, PlaybackSession.series_id)
    assert stored.pop("film") is None and stored.pop("k1") == "SERIES-2" and set(stored.values()) == {"SERIES-1"}
    completed = await db_session.execute(select(PlaybackCompletion.item_id, PlaybackCompletion.series_id))
    assert dict(completed.all()) == {"EP-0": "SERIES-1", "EP-1": "SERIES-2"}
    # Nothing is left to ask about.
    assert await repair(db_session, server) == {"missing": 0, "asked": 0, "series": 0, "lengths": 0, "calls": 0}


@pytest.mark.asyncio
async def test_only_an_imported_play_learns_how_long_its_title_lasts(db_session):
    db_session.add_all([
        an_import("film", "MOVIE-1"),
        an_import("opened", "MOVIE-1", seconds=0),
        an_import("song", "SONG-1", item_type="Audio"),
        an_import("collected", "MOVIE-1", session_key="collected"),
        an_import("unknown", "MOVIE-2", item_name="Test Movie"),
        a_known_film("MOVIE-1"), a_known_film("MOVIE-2", "Test Movie", 2),
    ])
    await db_session.commit()
    server = a_server([
        {"Id": "MOVIE-1", "Type": "Movie", "Name": "An Episode", "RunTimeTicks": 2 * HOUR},
        {"Id": "MOVIE-2", "Type": "Movie", "Name": "Test Movie"},
        {"Id": "SONG-1", "Type": "Audio", "Name": "An episode", "RunTimeTicks": HOUR},
    ])

    result = await repair(db_session, server)

    assert (result["missing"], result["lengths"], result["calls"]) == (2, 1, 1)
    lengths = await by_key(db_session, PlaybackSession.runtime_ticks)
    assert {key for key, length in lengths.items() if length} == {"js_film"}
    assert lengths["js_film"] == 2 * HOUR


@pytest.mark.asyncio
async def test_every_imported_title_learns_its_length_in_one_pass(db_session):
    """Several are written at once, and what comes after them is still reached."""
    db_session.add_all([an_import(f"film-{n}", f"MOVIE-{n}", item_name=f"Test Movie {n}") for n in range(3)])
    db_session.add_all([a_known_film(f"MOVIE-{n}", f"Test Movie {n}", n) for n in range(3)])
    await db_session.commit()

    result = await repair(db_session, a_server([
        {"Id": f"MOVIE-{n}", "Type": "Movie", "Name": f"Test Movie {n}", "RunTimeTicks": (n + 1) * HOUR} for n in range(3)
    ]))

    assert result["lengths"] == 3
    assert await by_key(db_session, PlaybackSession.runtime_ticks) == {f"js_film-{n}": (n + 1) * HOUR for n in range(3)}


@pytest.mark.asyncio
async def test_an_imported_series_is_not_compared_episode_by_episode(db_session, monkeypatch):
    """A series of a thousand episodes, all of them watched, would hold everything else up for seconds."""
    names = [f"Test Story {n}" for n in range(40)]
    db_session.add_all([
        an_import(str(n), "SERIES-1", item_type="Episode", series_name="Test Series", item_name=name) for n, name in enumerate(names)
    ])
    await db_session.commit()
    compare = Mock(wraps=play_titles._is_the_episode)
    monkeypatch.setattr(play_titles, "_is_the_episode", compare)

    await repair(db_session, a_server(
        [{"Id": "SERIES-1", "Type": "Series", "Name": "Test Series"}],
        episodes={"SERIES-1": [{"Name": name, "RunTimeTicks": HOUR + n * TICK} for n, name in enumerate(names)]},
    ))

    assert await by_key(db_session, PlaybackSession.runtime_ticks) == {f"js_{n}": HOUR + n * TICK for n in range(40)}
    assert compare.call_count == len(names)


@pytest.mark.asyncio
async def test_what_is_written_is_looked_up_by_the_index_of_the_items(db_session):
    """There are thousands of titles the first time, and PostgreSQL serves no other comparison by an index."""
    db_session.add_all([an_episode(f"k{n}", f"EP-{n}") for n in range(2)])
    await db_session.commit()
    sent = []

    def note(_conn, _cursor, statement, *_rest):
        sent.append(statement)

    engine = db_session.bind.sync_engine
    event.listen(engine, "before_cursor_execute", note)
    try:
        await repair(db_session, a_server([{"Id": f"EP-{n}", **EPISODE} for n in range(2)]))
    finally:
        event.remove(engine, "before_cursor_execute", note)

    [written] = [statement for statement in sent if statement.startswith("UPDATE playback_sessions")]
    assert "playback_sessions.item_id = " in written
    assert set((await by_key(db_session, PlaybackSession.series_id)).values()) == {"SERIES-1"}


@pytest.mark.asyncio
async def test_a_length_changes_nothing_a_player_sees_or_earns(db_session):
    """No XP, no trophy, no title counted as watched, and the screens still see an imported play."""
    db_session.add_all([an_import("film", "MOVIE-1", seconds=2 * 3600), a_known_film("MOVIE-1")])
    await db_session.commit()

    await repair(db_session, a_server([{"Id": "MOVIE-1", "Type": "Movie", "Name": "An episode", "RunTimeTicks": 2 * HOUR}]))

    play = (await db_session.execute(
        select(PlaybackSession).execution_options(populate_existing=True)
    )).scalar_one()
    assert play.runtime_ticks == 2 * HOUR
    assert (play.duration_ticks, play.completed_at) == (0, None)
    assert _session_duration_seconds(play) == 2 * 3600
    assert session_meets_threshold(60 * TICK, play.duration_ticks)  # one minute is enough, as before
    for model in (PlaybackCompletion, XpLedger, UserAchievement):
        assert await db_session.scalar(select(func.count()).select_from(model)) == 0


@pytest.mark.asyncio
async def test_without_a_media_server_nothing_is_asked(db_session):
    assert await repair_play_titles(db_session) == {"error": "no_active_media_source"}


@pytest.mark.asyncio
@pytest.mark.parametrize(("trouble", "calls", "found"), [
    ({"status": 401}, 5, 0),  # its key was revoked
    ({"status": 503}, 5, 0),
    ({"fail_from": 3}, 3, 2),  # each call would wait for the timeout
    ({"status": 500, "refused": {1, 2, 3, 4, 6, 7, 8, 9}}, 16, 8),  # four refusals, then an answer, twice
])
async def test_a_server_that_answers_no_more_is_left_alone(db_session, monkeypatch, caplog, trouble, calls, found):
    monkeypatch.setattr(_media_server, "BATCH_SIZE", 1)
    plays = [an_episode(f"k{n}", f"EP-{n}") for n in range(12)]
    db_session.add_all(plays)
    await db_session.commit()

    result = await repair(db_session, a_server([{"Id": play.item_id, **EPISODE} for play in plays], **trouble))

    assert (result["calls"], result["series"]) == (calls, found)
    assert [record.levelname for record in caplog.records if "media server" in record.getMessage()] == ["WARNING"]


@pytest.mark.asyncio
async def test_a_play_keeps_the_series_the_collector_sees(db_session):
    """From its first poll, and on the title counted as watched it becomes."""
    def session(at, position):
        playing = emby_session(at=at, position_s=position, item="EP-1", item_type="Episode", runtime_s=10)
        playing["NowPlayingItem"] |= {"SeriesId": 12345, "SeriesName": "Test Series", "Genres": ["Drama"]}
        return playing

    await poll(db_session, T0, session(T0, 9))

    assert list((await by_key(db_session, PlaybackSession.series_id)).values()) == ["12345"]
    assert [done.series_id for done in await completions(db_session)] == ["12345"]


@pytest.mark.asyncio
@pytest.mark.parametrize("named", [
    {"Id": "SERIES-1", "Type": "Series", "Name": "Test Series"},
    {"Id": "EP-2", **EPISODE, "RunTimeTicks": HOUR},
])
async def test_an_imported_episode_is_described_whatever_its_entry_names(db_session, named):
    """The series in place of the episode, or the episode itself: the media server settles it."""
    await import_jellystats_backup(db_session, {"jf_playback_activity": [{
        "Id": "1", "UserId": "u1", "UserName": "Alice", "PlaybackDuration": 600,
        "ActivityDateInserted": "2026-01-01T20:00:00Z", "NowPlayingItemId": named["Id"], "EpisodeId": "EP-2",
        "SeriesName": "Test Series", "NowPlayingItemName": "Test Series - S01E02 - An episode",
    }]})
    listing = {"SERIES-1": [{"Name": "An episode", "ParentIndexNumber": 1, "IndexNumber": 2, "RunTimeTicks": HOUR}]}
    server = a_server([named], episodes=listing)

    await repair(db_session, server)

    for call in server.get.await_args_list:
        assert {"ParentIndexNumber", "IndexNumber", "RunTimeTicks"} <= set(call.kwargs["params"]["Fields"].split(","))
    assert await by_key(db_session, PlaybackSession.series_id) == {"js_1": "SERIES-1"}
    assert await by_key(db_session, PlaybackSession.runtime_ticks) == {"js_1": HOUR}

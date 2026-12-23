"""A play is imported once: neither beside the one MediaKeeper measured, nor from both lists of a backup."""
import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from core.datetimes import assume_utc
from models.playback_stats import PlaybackSession
from services.stats_aggregator.users_admin import merge_user_stats
from services.stats_import import (
    _already_here,
    import_jellystats_backup,
    purge_jellystats_import,
)

EVENING = datetime(2026, 3, 7, 20, 0, tzinfo=UTC)
MINUTE = timedelta(minutes=1)
HOUR = timedelta(hours=1)
FILM = {"item_id": "MOVIE-1", "item_name": "Test Movie", "item_type": "Movie"}
EPISODE = {
    "item_id": "EPISODE-3", "item_name": "The Third", "item_type": "Episode",
    "series_name": "Test Show", "season_number": 1, "episode_number": 3,
}


async def _measured(db, start: datetime, minutes: int, **more) -> None:
    end = start + minutes * MINUTE
    db.add(PlaybackSession(**{
        "session_key": f"alice-{start.timestamp()}", "user_id": "EMBY-1", "user_name": "alice", "started_at": start,
        "last_seen_at": end, "ended_at": end, "is_active": False, "watched_seconds": minutes * 60, "measured": True,
        **FILM, **more,
    }))
    await db.commit()


def _activity(number, closed: datetime, minutes: int, **more) -> dict:
    """The first list: a play under the moment its player was closed."""
    return {
        "Id": f"uuid-{number}", "UserId": "EMBY-1", "UserName": "alice", "NowPlayingItemId": "MOVIE-1",
        "NowPlayingItemName": "Test Movie", "PlaybackDuration": str(minutes * 60),
        "ActivityDateInserted": closed.strftime("%Y-%m-%dT%H:%M:%S.000Z"), "MediaStreams": [{"Type": "Video"}], **more,
    }


def _plugin(number, start: datetime, minutes: int, **more) -> dict:
    """The second: a play under the moment it started, on the clock of the media server."""
    return {
        "rowid": number, "UserId": "EMBY-1", "ItemId": "MOVIE-1", "ItemType": "Movie", "ItemName": "Test Movie",
        "PlayDuration": minutes * 60, "DateCreated": start.strftime("%Y-%m-%dT%H:%M:%S.000Z"), **more,
    }


async def _import(db, activity=(), plugin=(), users=()) -> tuple[int, int, list[str]]:
    """What it says it brought and left out, and the imported plays that are here after it."""
    report = await import_jellystats_backup(db, {
        "jf_playback_activity": list(activity), "jf_playback_reporting_plugin_data": list(plugin), "jf_users": list(users),
    })
    assert report["playback_errors"] + report["plugin_errors"] == 0
    keys = (await db.execute(select(PlaybackSession.session_key).where(PlaybackSession.session_key.like("js%")))).scalars()
    return (
        report["playback_imported"] + report["plugin_imported"], report["playback_skipped"] + report["plugin_skipped"],
        sorted(keys),
    )


@pytest.mark.parametrize("sittings, entry", [
    ([(0, 120)], _activity(1, EVENING + 120 * MINUTE, 120)),
    ([(0, 112)], _activity(1, EVENING + 200 * MINUTE, 112)),
    ([(0, 25), (60, 16)], _activity(1, EVENING + 76 * MINUTE, 41)),
    ([(0, 50), (60, 50)], _activity(1, EVENING + 120 * MINUTE, 120)),
    ([(30, 85)], _activity(1, EVENING + 120 * MINUTE, 120)),
    ([(0, 25)], _activity(1, EVENING + 120 * MINUTE, 120)),
    ([(0, 60)], _activity(1, EVENING + 40 * HOUR, 40 * 60)),
    ([(0, 120)], _plugin(1, EVENING, 120)),
    ([(0, 120)], _plugin(1, EVENING + 2 * HOUR, 120)),
    ([(0, 120)], _plugin(1, EVENING - 5 * HOUR, 120)),
    ([(0, 112)], _plugin(1, EVENING, 200)),
], ids=[
    "watched straight through", "left paused at the credits", "in two sittings", "MediaKeeper restarted in the middle",
    "MediaKeeper joined on the way",
    "the television turned off", "the computer left on for two days", "second list", "east of Greenwich",
    "west of Greenwich", "second list, pauses included",
])
async def test_a_play_measured_here_is_not_imported(db_session, sittings, entry):
    for start, minutes in sittings:
        await _measured(db_session, EVENING + start * MINUTE, minutes)
    block = {"activity" if "Id" in entry else "plugin": [entry]}
    assert await _import(db_session, **block) == (0, 1, [])


@pytest.mark.parametrize("more", [
    {"UserId": "EMBY-2", "UserName": "bob"},
    {"NowPlayingItemId": "MOVIE-2", "NowPlayingItemName": "Another Movie"},
    {"ActivityDateInserted": (EVENING - 22 * HOUR).isoformat()},
], ids=["another member", "another title", "the day before"])
async def test_any_other_play_is_imported(db_session, more):
    await _measured(db_session, EVENING, 120)
    assert await _import(db_session, [_activity(1, EVENING + 2 * HOUR, 120, **more)]) == (1, 0, ["js_uuid-1"])


@pytest.mark.parametrize("more, known", [
    ({"NowPlayingItemName": "Test Show - S01E03 - Something else"}, True),
    ({"NowPlayingItemName": "THE THIRD!"}, True),
    ({"NowPlayingItemName": "Untold", "EpisodeId": "EPISODE-3"}, True),
    ({"NowPlayingItemName": "Test Show - S01E04 - The Fourth", "EpisodeId": "EPISODE-4"}, False),
], ids=["its place", "its name", "its id", "the next one"])
async def test_an_episode_is_told_by_any_of_its_names(db_session, more, known):
    """One list files it under its series, and the server may have given it another id since."""
    await _measured(db_session, EVENING, 40, **EPISODE)
    entry = _activity(1, EVENING + 40 * MINUTE, 40, NowPlayingItemId="SERIES-1", SeriesName="Test Show", **more)
    assert (await _import(db_session, [entry]))[:2] == ((0, 1) if known else (1, 0))


async def test_a_song_the_server_made_again(db_session):
    await _measured(db_session, EVENING, 4, item_id="SONG-1", item_name="Test Song", item_type="Audio")
    song = {"NowPlayingItemId": "SONG-2", "MediaStreams": [{"Type": "Audio"}]}
    entries = [
        _activity(1, EVENING + 4 * MINUTE, 4, NowPlayingItemName="Test Song", **song),
        _activity(2, EVENING + 9 * MINUTE, 4, NowPlayingItemName="Another Song", **song),
    ]
    assert await _import(db_session, entries) == (1, 1, ["js_uuid-2"])
    assert await db_session.scalar(select(PlaybackSession.item_type).where(PlaybackSession.item_name == "Another Song")) == "Audio"


async def test_both_lists_of_a_backup_give_a_play_once(db_session):
    """Whether measured here or not, and imported again."""
    before = EVENING - timedelta(days=9)
    await _measured(db_session, EVENING, 60)
    activity = [_activity(1, EVENING + HOUR, 60), _activity(2, before + HOUR, 60)]
    plugin = [_plugin(1, EVENING, 60), _plugin(2, before, 70), _plugin(3, before - timedelta(days=9), 60)]
    assert await _import(db_session, activity, plugin) == (2, 3, ["js_uuid-2", "jsplugin_3"])
    assert await _import(db_session, activity, plugin) == (0, 5, ["js_uuid-2", "jsplugin_3"])


async def test_a_play_one_list_took_from_the_other(db_session):
    """Copied with its start for a date, and nothing of its tracks."""
    copied = _activity(7, EVENING, 60, Id="7", MediaStreams=None, RemoteEndPoint=None, imported=True)
    assert await _import(db_session, [copied], [_plugin(7, EVENING, 60)]) == (1, 1, ["js_7"])
    assert assume_utc(await db_session.scalar(select(PlaybackSession.started_at))) == EVENING


async def test_a_play_is_filed_at_the_time_it_was_watched(db_session):
    """Closed at midnight, it was that evening's."""
    midnight = EVENING + 4 * HOUR
    await _import(db_session, [_activity(1, midnight, 120)])
    [row] = (await db_session.execute(select(PlaybackSession))).scalars()
    assert (assume_utc(row.started_at), assume_utc(row.ended_at)) == (midnight - 2 * HOUR, midnight)
    assert row.watched_by_hour == {"2026-03-07T22": 3600, "2026-03-07T23": 3600}


@pytest.mark.parametrize("measured", [[], [0], [61], [0, 61]], ids=["neither", "the first", "the second", "both"])
async def test_twice_in_a_row_what_is_not_measured_is_imported(db_session, measured):
    for start in measured:
        await _measured(db_session, EVENING + start * MINUTE, 60)
    entries = [_activity(2, EVENING + 121 * MINUTE, 60), _activity(1, EVENING + 60 * MINUTE, 60)]
    missing = [f"js_uuid-{number}" for number, start in ((1, 0), (2, 61)) if start not in measured]
    assert await _import(db_session, entries) == (len(missing), 2 - len(missing), missing)


async def test_a_play_here_answers_for_one_only(db_session):
    """The same film that morning, ten minutes shorter in the other tool: what is left is no other play."""
    await _measured(db_session, EVENING - 10 * HOUR, 120)
    entries = [_activity(1, EVENING - 8 * HOUR, 110), _activity(2, EVENING + 2 * HOUR, 120)]
    assert await _import(db_session, entries) == (1, 1, ["js_uuid-2"])


async def test_a_row_of_an_older_version_covers_months_and_counts_one_play(db_session):
    """It kept one row for a cartoon played again and again on one device, from the first time to the last."""
    await _measured(db_session, EVENING - timedelta(days=60), 11, ended_at=EVENING, last_seen_at=EVENING)
    entries = [_activity(number, EVENING - timedelta(days=10 * number), 11) for number in range(4)]
    assert (await _import(db_session, entries))[:2] == (3, 1)


async def test_an_account_merged_into_another_keeps_its_plays_once(db_session):
    await _measured(db_session, EVENING, 60, user_id="EMBY-OLD")
    await _measured(db_session, EVENING + timedelta(days=5), 60)
    await merge_user_stats(db_session, "EMBY-OLD", "EMBY-1")
    old = {"UserId": "EMBY-OLD"}
    activity = [_activity(1, EVENING + HOUR, 60, **old), _activity(2, EVENING - timedelta(days=5), 60, **old)]
    plugin, users = [_plugin(1, EVENING, 60, **old)], [{"Id": "EMBY-OLD", "Name": "alice"}]
    for expected in ((1, 2, ["js_uuid-2"]), (0, 3, ["js_uuid-2"])):  # imported twice
        assert await _import(db_session, activity, plugin, users) == expected


async def test_the_backup_of_another_install_brings_nothing_twice(db_session):
    """The other tool installed again numbers the same plays anew."""
    assert (await _import(db_session, [_activity("a", EVENING + HOUR, 60)]))[0] == 1
    assert await _import(db_session, [_activity("b", EVENING + HOUR, 60)]) == (0, 1, ["js_uuid-a"])


async def test_a_play_joined_near_its_end_is_imported(db_session):
    """MediaKeeper was installed that evening: the last minutes do not stand for the film."""
    await _measured(db_session, EVENING + 110 * MINUTE, 10)
    assert await _import(db_session, [_activity(1, EVENING + 2 * HOUR, 120)]) == (1, 0, ["js_uuid-1"])


async def test_an_entry_without_a_length_is_told_by_its_moment(db_session):
    await _measured(db_session, EVENING, 60)
    entries = [_activity(1, EVENING + 5 * MINUTE, 0), _activity(2, EVENING + 5 * HOUR, -1)]
    assert await _import(db_session, entries) == (1, 1, ["js_uuid-2"])


async def test_the_application_answers_during_the_import(db_session, monkeypatch):
    """Nothing is written for a play left out: the import gives way by itself."""
    monkeypatch.setattr(_already_here, "_ENTRIES_BETWEEN_BREATHS", 10)
    await _measured(db_session, EVENING, 60)
    turns, seen = 0, []
    hold = _already_here.PlaysHere.hold
    monkeypatch.setattr(_already_here.PlaysHere, "hold", lambda *args, **more: seen.append(turns) or hold(*args, **more) or True)

    async def the_rest():
        nonlocal turns
        while True:
            turns += 1
            await asyncio.sleep(0)

    others = asyncio.create_task(the_rest())
    try:
        await _import(db_session, [_activity(number, EVENING + HOUR, 60) for number in range(100)])
        before = len(seen)
        await _import(db_session, plugin=[_plugin(number + 1, EVENING, 60) for number in range(100)])
    finally:
        others.cancel()
    assert seen[before - 1] - seen[0] >= 9
    assert seen[-1] - seen[before] >= 9


async def test_a_purge_takes_back_the_import_alone_and_says_how_much(db_session):
    await _measured(db_session, EVENING, 60)
    before = EVENING - timedelta(days=30)
    activity, plugin = [_activity(1, before, 60)], [_plugin(1, before - timedelta(days=1), 60)]
    assert (await _import(db_session, activity, plugin))[0] == 2

    purged = await purge_jellystats_import(db_session)

    assert purged == {"purged_playback": 1, "purged_plugin": 1, "total_purged": 2}
    assert len((await db_session.execute(select(PlaybackSession.id))).all()) == 1  # what was measured here

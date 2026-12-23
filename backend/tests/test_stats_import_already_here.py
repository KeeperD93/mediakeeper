"""A play is imported once: neither beside the one MediaKeeper measured, nor from both lists of a backup."""
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from models.playback_stats import PlaybackSession
from services.stats_import import import_jellystats_backup, purge_jellystats_import

EVENING = datetime(2026, 3, 7, 20, 0, tzinfo=UTC)
HOUR = 3600


async def _measured(db, start: datetime, seconds: int, **more) -> None:
    db.add(PlaybackSession(**{
        "session_key": f"alice-{start.timestamp()}", "user_id": "EMBY-1", "user_name": "alice", "item_id": "MOVIE-1",
        "item_name": "Test Movie", "item_type": "Movie", "started_at": start, "last_seen_at": start + timedelta(seconds=seconds),
        "ended_at": start + timedelta(seconds=seconds), "is_active": False, "watched_seconds": seconds, "measured": True, **more,
    }))
    await db.commit()


def _activity(number: int, date: datetime, seconds: int, **more) -> dict:
    return {
        "Id": number, "UserId": "EMBY-1", "UserName": "alice", "NowPlayingItemId": "MOVIE-1",
        "NowPlayingItemName": "Test Movie", "PlaybackDuration": seconds, "ActivityDateInserted": date.isoformat(), **more,
    }


def _plugin(number: int, date: datetime, seconds: int, **more) -> dict:
    return {
        "rowid": number, "UserId": "EMBY-1", "ItemId": "MOVIE-1", "ItemType": "Movie", "ItemName": "Test Movie",
        "PlayDuration": seconds, "DateCreated": date.isoformat(), **more,
    }


async def _import(db, activity=(), plugin=()) -> tuple[int, int, list[str]]:
    """What it says it brought and left out, and the imported plays that are here after it."""
    report = await import_jellystats_backup(db, {
        "jf_playback_activity": list(activity), "jf_playback_reporting_plugin_data": list(plugin),
    })
    keys = (await db.execute(select(PlaybackSession.session_key).where(PlaybackSession.session_key.like("js%")))).scalars()
    return (
        report["playback_imported"] + report["plugin_imported"], report["playback_skipped"] + report["plugin_skipped"],
        sorted(keys),
    )


@pytest.mark.parametrize("date", [EVENING, EVENING + timedelta(hours=2)], ids=["dated at its start", "dated at its end"])
@pytest.mark.parametrize("entry", [_activity, _plugin])
async def test_a_play_measured_here_is_not_imported(db_session, entry, date):
    await _measured(db_session, EVENING, 2 * HOUR)
    block = {"activity" if entry is _activity else "plugin": [entry(1, date, 2 * HOUR)]}
    assert await _import(db_session, **block) == (0, 1, [])


@pytest.mark.parametrize("more", [
    {"UserId": "EMBY-2"},  # somebody else, the same film at the same time
    {"NowPlayingItemId": "MOVIE-2", "NowPlayingItemName": "Another Movie"},  # on another screen
    {"ActivityDateInserted": (EVENING - timedelta(days=1)).isoformat()},  # the day before
], ids=["another member", "another title", "another day"])
async def test_any_other_play_is_imported(db_session, more):
    await _measured(db_session, EVENING, 2 * HOUR)
    assert await _import(db_session, [_activity(1, EVENING, 2 * HOUR, **more)]) == (1, 0, ["js_1"])


async def test_an_episode_is_told_by_any_of_its_names(db_session):
    """One list files it under its series, and the server may have given it another id since."""
    await _measured(
        db_session, EVENING, 2400, item_id="EPISODE-3", item_type="Episode", item_name="The Third",
        series_name="Test Show", season_number=1, episode_number=3,
    )
    shown = {"NowPlayingItemId": "SERIES-1", "SeriesName": "Test Show"}
    same = [
        _activity(1, EVENING, 2400, **shown, NowPlayingItemName="Test Show - S01E03 - Something else"),
        _activity(2, EVENING, 2400, **shown, NowPlayingItemName="THE THIRD!"),
        _activity(3, EVENING, 2400, **shown, NowPlayingItemName="Untold", EpisodeId="EPISODE-3"),
    ]
    next_one = _activity(4, EVENING, 2400, **shown, NowPlayingItemName="Test Show - S01E04 - The Fourth", EpisodeId="EPISODE-4")
    assert await _import(db_session, [*same, next_one]) == (1, 3, ["js_4"])


async def test_both_lists_of_a_backup_give_a_play_once(db_session):
    first, second = EVENING, EVENING + timedelta(hours=1)
    # The same film twice in a row, in one list: two plays.
    activity = [_activity(1, first, HOUR), _activity(2, second, HOUR)]
    plugin = [_plugin(1, first + timedelta(minutes=1), HOUR), _plugin(2, first - timedelta(days=9), HOUR)]
    assert await _import(db_session, activity, plugin) == (3, 1, ["js_1", "js_2", "jsplugin_2"])
    # Imported again, nothing comes twice.
    assert await _import(db_session, activity, plugin) == (0, 4, ["js_1", "js_2", "jsplugin_2"])


async def test_a_play_cut_in_two_here_is_still_one(db_session):
    """The server of MediaKeeper restarted in the middle of the film."""
    await _measured(db_session, EVENING, 3000)
    await _measured(db_session, EVENING + timedelta(seconds=3600), 3000)
    assert await _import(db_session, [_activity(1, EVENING, 2 * HOUR)]) == (0, 1, [])


async def test_a_play_joined_near_its_end_is_imported(db_session):
    """MediaKeeper was installed that evening: the last minutes do not stand for the film."""
    await _measured(db_session, EVENING + timedelta(minutes=110), 600)
    assert await _import(db_session, [_activity(1, EVENING, 2 * HOUR)]) == (1, 0, ["js_1"])


async def test_an_entry_without_a_length_is_told_by_its_moment(db_session):
    await _measured(db_session, EVENING, HOUR)
    entries = [_activity(1, EVENING + timedelta(minutes=5), 0), _activity(2, EVENING + timedelta(hours=5), 0)]
    assert await _import(db_session, entries) == (1, 1, ["js_2"])


async def test_a_purge_takes_back_the_import_alone_and_says_how_much(db_session):
    """Then the same backup, imported again, leaves out what an older version had doubled."""
    await _measured(db_session, EVENING, HOUR)
    before = EVENING - timedelta(days=30)
    activity, plugin = [_activity(1, before, HOUR)], [_plugin(1, before - timedelta(days=1), HOUR)]
    assert (await _import(db_session, activity, plugin))[0] == 2

    purged = await purge_jellystats_import(db_session)

    assert purged == {"purged_playback": 1, "purged_plugin": 1, "total_purged": 2}
    assert len((await db_session.execute(select(PlaybackSession.id))).all()) == 1  # what was measured here

"""An import only brings the days on which nothing was recorded, by MediaKeeper or by another list."""
import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from core.datetimes import assume_utc
from models.playback_stats import PlaybackSession
from services.stats_import import (
    _already_here,
    import_jellystats_backup,
    purge_jellystats_import,
)

EVENING = datetime(2026, 3, 7, 20, 0, tzinfo=UTC)
MINUTE = timedelta(minutes=1)
HOUR = timedelta(hours=1)
DAY = timedelta(days=1)


async def _measured(db, start: datetime, minutes: int, **more) -> None:
    end = start + minutes * MINUTE
    db.add(PlaybackSession(**{
        "session_key": f"alice-{start.timestamp()}", "user_id": "EMBY-1", "user_name": "alice", "item_id": "MOVIE-1",
        "item_name": "Test Movie", "item_type": "Movie", "started_at": start, "last_seen_at": end, "ended_at": end,
        "is_active": False, "watched_seconds": minutes * 60, "measured": True, **more,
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


def _copied(number, start: datetime, minutes: int) -> dict:
    """A play of the second list that the other tool copied into the first: its start for a date, no tracks."""
    return _activity(number, start, minutes, Id=str(number), MediaStreams=None, RemoteEndPoint=None, imported=True)


async def _import(db, activity=(), plugin=()) -> tuple[int, int, list[str]]:
    """What it says it brought and left out, and the imported plays that are here after it."""
    report = await import_jellystats_backup(db, {
        "jf_playback_activity": list(activity), "jf_playback_reporting_plugin_data": list(plugin),
    })
    assert report["playback_errors"] + report["plugin_errors"] == 0
    keys = (await db.execute(select(PlaybackSession.session_key).where(PlaybackSession.session_key.like("js%")))).scalars()
    return (
        report["playback_imported"] + report["plugin_imported"], report["playback_skipped"] + report["plugin_skipped"],
        sorted(keys),
    )


@pytest.mark.parametrize("entry", [
    _activity(1, EVENING + 2 * HOUR, 120),
    _activity(1, EVENING + 10 * HOUR, 120),
    _activity(1, EVENING + 40 * HOUR, 40 * 60),
    _activity(1, EVENING + 2 * HOUR, 120, UserId="EMBY-OLD", NowPlayingItemId="MOVIE-9", NowPlayingItemName="Its Former Name"),
    _plugin(1, EVENING, 120),
    _plugin(1, EVENING + (2 + 14) * HOUR, 120),
    _plugin(1, EVENING - (2 + 14) * HOUR, 120),
], ids=[
    "closed at its end", "left paused all night", "left on for two days", "under other names", "second list",
    "far east of Greenwich", "far west of it",
])
async def test_a_day_recorded_here_brings_nothing(db_session, entry):
    await _measured(db_session, EVENING, 120)
    block = {"activity" if "Id" in entry else "plugin": [entry]}
    assert await _import(db_session, **block) == (0, 1, [])


async def test_whatever_was_recorded_says_mediakeeper_was_there(db_session):
    """Bob in front of a live channel, still on: Alice was watched over as well."""
    await _measured(
        db_session, EVENING, 0, user_id="EMBY-2", user_name="bob", item_type="TvChannel", item_name="Test Channel",
        is_active=True, ended_at=None,
    )
    assert await _import(db_session, [_activity(1, EVENING + 3 * HOUR, 120)]) == (0, 1, [])


async def test_the_days_nobody_recorded_are_imported(db_session):
    """Before MediaKeeper was installed, and while it was stopped for a while."""
    for day in (0, 1, 6):
        await _measured(db_session, EVENING + day * DAY, 120)
    entries = [_activity(day, EVENING + day * DAY + 2 * HOUR, 120) for day in range(-3, 7)]
    assert await _import(db_session, entries) == (7, 3, [f"js_uuid-{day}" for day in (-1, -2, -3, 2, 3, 4, 5)])


async def test_a_row_of_an_older_version_stands_for_its_first_and_last_days(db_session):
    """It kept one row for a cartoon played again and again on one device, and lost what was between."""
    await _measured(db_session, EVENING - 30 * DAY, 11, ended_at=EVENING, last_seen_at=EVENING)
    entries = [_activity(number, EVENING - 10 * number * DAY, 11) for number in range(4)]
    assert await _import(db_session, entries) == (2, 2, ["js_uuid-1", "js_uuid-2"])


async def test_the_second_list_fills_the_days_of_the_first(db_session):
    """And the same backup, imported again, brings nothing."""
    activity = [_activity(1, EVENING + 2 * HOUR, 120), _activity(2, EVENING + 5 * HOUR, 120)]
    plugin = [_plugin(1, EVENING, 200), _plugin(2, EVENING - DAY, 60), _plugin(3, EVENING - DAY + HOUR, 60)]
    kept = ["js_uuid-1", "js_uuid-2", "jsplugin_2", "jsplugin_3"]
    assert await _import(db_session, activity, plugin) == (4, 1, kept)
    assert await _import(db_session, activity, plugin) == (0, 5, kept)
    # Measured here, that evening is not that of the second list either.
    await purge_jellystats_import(db_session)
    await _measured(db_session, EVENING, 120)
    assert await _import(db_session, activity, plugin) == (2, 3, kept[2:])


async def test_a_day_taken_from_the_second_list_is_not_told_again_by_the_first(db_session):
    """An older version refused the plays without tracks, and took the second list alone."""
    plugin, refused = [_plugin(7, EVENING, 120)], [_activity(1, EVENING + 2 * HOUR, 118, MediaStreams=None)]
    await _import(db_session, [], plugin)
    assert await _import(db_session, refused, plugin) == (0, 2, ["jsplugin_7"])


async def test_a_play_the_other_tool_copied_is_told_by_its_number(db_session):
    copied, plugin = [_copied(7, EVENING, 60)], [_plugin(7, EVENING, 60, ItemType="Audio")]
    assert await _import(db_session, copied, plugin) == (1, 0, ["jsplugin_7"])
    [song] = (await db_session.execute(select(PlaybackSession))).scalars()
    assert (song.item_type, song.library_name) == ("Audio", "Musique")
    assert await _import(db_session, copied) == (0, 1, ["jsplugin_7"])

    # From a backup without the second list.
    await purge_jellystats_import(db_session)
    assert await _import(db_session, copied) == (1, 0, ["js_7"])
    assert assume_utc(await db_session.scalar(select(PlaybackSession.started_at))) == EVENING
    assert await _import(db_session, copied, plugin) == (0, 1, ["js_7"])


async def test_the_other_tool_saw_the_day_of_a_copied_play(db_session):
    copied = [_copied(7, EVENING - HOUR, 60), _copied(8, EVENING - 3 * DAY, 60)]
    assert await _import(db_session, [_activity(1, EVENING + HOUR, 60), *copied]) == (2, 1, ["js_8", "js_uuid-1"])


async def test_the_backup_of_another_install_brings_nothing_twice(db_session):
    """The other tool installed again numbers the same plays anew."""
    assert (await _import(db_session, [_activity("a", EVENING + HOUR, 60)]))[0] == 1
    again = [_activity("b", EVENING + HOUR, 60), _activity("c", EVENING + 3 * DAY, 60)]
    assert await _import(db_session, again) == (1, 1, ["js_uuid-a", "js_uuid-c"])


async def test_a_later_backup_brings_what_followed_that_evening(db_session):
    """What came from the same backup before keeps nothing of it out."""
    first, second = _activity(1, EVENING + HOUR, 60), _activity(2, EVENING + 3 * HOUR, 60)
    assert await _import(db_session, [first]) == (1, 0, ["js_uuid-1"])
    assert await _import(db_session, [first, second]) == (1, 1, ["js_uuid-1", "js_uuid-2"])


@pytest.mark.parametrize("minutes, before, watched", [(120, 2, 2), (40 * 60, 40, 24), (-1, 0, 0)], ids=["a film", "left on", "no length"])
async def test_a_play_is_filed_at_the_time_it_was_watched(db_session, minutes, before, watched):
    """Closed at midnight, it was that evening's."""
    midnight = EVENING + 4 * HOUR
    await _import(db_session, [_activity(1, midnight, minutes)])
    [row] = (await db_session.execute(select(PlaybackSession))).scalars()
    start = midnight - before * HOUR
    assert (assume_utc(row.started_at), assume_utc(row.ended_at)) == (start, start + watched * HOUR)
    assert (row.watched_seconds, len(row.watched_by_hour or {})) == (watched * 3600, watched)


@pytest.mark.parametrize("streams, kind", [
    ([{"Type": "Audio"}], "Audio"), ([{"Type": "Audio"}, {"Type": "Video"}], "Movie"), ([], "Movie"), (None, "Movie"),
])
async def test_what_has_no_picture_is_music(db_session, streams, kind):
    await _import(db_session, [_activity(1, EVENING, 4, MediaStreams=streams)])
    [row] = (await db_session.execute(select(PlaybackSession))).scalars()
    assert (row.item_type, row.library_name) == (kind, "Musique" if kind == "Audio" else "Films")


async def test_an_episode_and_a_track_told_in_part(db_session):
    """A number in small letters, and a track whose fields are null."""
    unknown = [{"Type": kind, "Codec": None, "Height": None} for kind in ("Video", "Audio")]
    await _import(db_session, [_activity(1, EVENING, 40, SeriesName="Test Show", NowPlayingItemName="Test Show - s01e03 - The Third", MediaStreams=unknown)])
    [row] = (await db_session.execute(select(PlaybackSession))).scalars()
    assert (row.season_number, row.episode_number, row.item_name) == (1, 3, "The Third")
    assert (row.video_codec, row.audio_codec, row.resolution) == (None, None, None)


async def test_a_row_nobody_can_read_is_counted_and_keeps_none_of_the_others(db_session):
    entries = [
        _activity(1, EVENING, 4, PlaybackDuration="a while"), _activity(2, EVENING, 4, PlaybackDuration=-1),
        _activity(3, EVENING, 4, Id=None), {key: value for key, value in _copied(4, EVENING, 4).items() if key != "Id"},
        _activity(5, EVENING, 4, UserId=None, UserName=None, NowPlayingItemId=None, NowPlayingItemName=None),
    ]
    report = await import_jellystats_backup(db_session, {"jf_playback_activity": entries})
    assert (report["playback_imported"], report["playback_errors"]) == (2, 3)


@pytest.mark.parametrize("minutes, hours", [(40 * 60, 24), (-1, 0)], ids=["left on", "no length"])
async def test_the_second_list_is_held_to_the_same_limits(db_session, minutes, hours):
    await _import(db_session, plugin=[_plugin(1, EVENING, minutes, UserId=None, ItemId=None, ItemName=None)])
    [row] = (await db_session.execute(select(PlaybackSession))).scalars()
    assert (assume_utc(row.ended_at), row.watched_seconds) == (EVENING + hours * HOUR, hours * 3600)


async def test_the_application_answers_during_the_import(db_session, monkeypatch):
    """Nothing is written for a play left out: the import gives way by itself."""
    monkeypatch.setattr(_already_here, "_ENTRIES_BETWEEN_BREATHS", 10)
    await _measured(db_session, EVENING, 60)
    turns, seen = 0, []
    around = _already_here.HoursRecorded.around
    monkeypatch.setattr(_already_here.HoursRecorded, "around", lambda *args: seen.append(turns) or around(*args))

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
    before = EVENING - 30 * DAY
    assert (await _import(db_session, [_activity(1, before, 60)], [_plugin(1, before - 2 * DAY, 60)]))[0] == 2

    purged = await purge_jellystats_import(db_session)

    assert purged == {"purged_playback": 1, "purged_plugin": 1, "total_purged": 2}
    assert len((await db_session.execute(select(PlaybackSession.id))).all()) == 1  # what was measured here

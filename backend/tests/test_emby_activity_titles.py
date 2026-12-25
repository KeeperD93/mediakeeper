"""The activity feed names the title and the device whatever the language of the media server."""
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest

import services.emby.activity as activity
import services.emby.activity_titles as activity_titles
from models.playback_stats import PlaybackSession

NOW = datetime(2026, 6, 1, 20, tzinfo=UTC)
FILM = {"Id": "film", "Name": "Test Movie", "Type": "Movie"}
EPISODE = {
    "Id": "episode", "Name": "Test Episode", "Type": "Episode", "SeriesName": "Test Show",
    "ParentIndexNumber": 2, "IndexNumber": 3,
}


def _entry(item_id="film", kind="playback.start", at=NOW, user="emby-alice"):
    return {
        # As Emby writes it, seven decimals included.
        "Date": at.strftime("%Y-%m-%dT%H:%M:%S.0000000Z"), "Type": kind, "Severity": "Info", "UserId": user,
        "Id": 1, "ItemId": item_id, "Name": "Alice hat die Wiedergabe von … auf … gestartet",
    }


def _play(item_id="film", user="emby-alice", at=NOW, name="Test Movie", device="Test TV", **values):
    return PlaybackSession(
        session_key=f"{item_id}-{user}-{at.isoformat()}", user_id=user, user_name=user, item_id=item_id, item_name=name,
        item_type="Movie", started_at=at, device_name=device, **values,
    )


@pytest.fixture
def emby(monkeypatch):
    """Emby with a film and an episode, and the ids it was asked about."""
    activity._reset_activity_cache()
    server = MagicMock(items=[FILM, EPISODE], entries=[], asked=[])

    async def get(_url, params, headers):
        ids = params["Ids"].split(",")
        server.asked.append(set(ids))
        return MagicMock(json=lambda: {"Items": [item for item in server.items if item["Id"] in ids]})

    monkeypatch.setattr(activity, "_get_raw_entries", AsyncMock(side_effect=lambda _db: server.entries))
    monkeypatch.setattr(activity, "_resolve_user_names", AsyncMock(return_value={"emby-alice": "Alice"}))
    monkeypatch.setattr(activity_titles, "_get_emby_config", AsyncMock(return_value=("http://emby.example.test", "k")))
    monkeypatch.setattr(activity_titles, "get_internal_client", lambda: MagicMock(get=get))
    yield server
    activity._reset_activity_cache()


async def _feed(db):
    return [
        {key: entry[key] for key in ("media", "title", "device") if key in entry}
        for entry in await activity.get_activity_logs(db)
    ]


@pytest.mark.asyncio
async def test_the_title_is_found_by_its_id(db_session, emby):
    emby.entries = [_entry(), _entry("episode"), _entry("episode", "playback.stop")]

    assert await _feed(db_session) == [
        {"media": "Test Movie", "title": "Test Movie", "device": ""},
        {"media": "Test Show S02E03 - Test Episode", "title": "Test Show", "device": ""},
        {"media": "Test Show S02E03 - Test Episode", "title": "Test Show", "device": ""},
    ]


@pytest.mark.asyncio
async def test_the_device_is_that_of_the_play_it_tells_of(db_session, emby):
    db_session.add_all([
        _play(at=NOW + timedelta(seconds=40), device="Test Phone"),
        _play(at=NOW - timedelta(minutes=2), device="Test TV"),
        _play(at=NOW, user="emby-bob", device="Bob's TV"),
    ])
    await db_session.commit()
    emby.entries = [_entry(), _entry(at=NOW + timedelta(hours=1)), _entry(kind="playback.stop")]

    assert [entry["device"] for entry in await _feed(db_session)] == ["Test Phone", "", ""]


@pytest.mark.asyncio
async def test_a_title_gone_since_keeps_the_name_it_was_played_under(db_session, emby):
    db_session.add(_play("episode", name="Test Episode", series_name="Test Show", season_number=2, episode_number=3))
    await db_session.commit()
    emby.items = []
    emby.entries = [_entry("episode", at=NOW + timedelta(minutes=1)), _entry("film")]

    assert await _feed(db_session) == [
        {"media": "Test Show S02E03 - Test Episode", "title": "Test Show", "device": "Test TV"}, {},
    ]


@pytest.mark.asyncio
async def test_a_server_installed_again_gives_the_id_to_another_title(db_session, emby):
    db_session.add(_play(name="Old Movie", at=NOW - timedelta(days=90)))
    await db_session.commit()
    emby.entries = [_entry()]
    assert (await _feed(db_session))[0]["media"] == "Test Movie"

    activity._reset_activity_cache()
    emby.items = []
    assert await _feed(db_session) == [{}]


@pytest.mark.asyncio
async def test_emby_is_asked_once_even_for_a_title_it_no_longer_has(db_session, emby):
    emby.entries = [_entry(), _entry("gone")]
    await _feed(db_session)
    await _feed(db_session)
    assert emby.asked == [{"film", "gone"}]

    emby.entries.append(_entry("episode"))
    await _feed(db_session)
    assert emby.asked[1:] == [{"episode"}]


@pytest.mark.asyncio
async def test_the_feed_stands_when_emby_does_not_answer(db_session, emby, monkeypatch):
    monkeypatch.setattr(activity_titles, "get_internal_client", lambda: MagicMock(get=AsyncMock(side_effect=OSError)))
    emby.entries = [_entry()]

    [entry] = await activity.get_activity_logs(db_session)
    assert entry["user"] == "Alice" and "media" not in entry


@pytest.mark.asyncio
@pytest.mark.parametrize("without", ["ItemId", "Date", "Id"])
async def test_an_entry_that_lacks_something_is_still_listed(db_session, emby, without):
    entry = _entry()
    del entry[without]
    emby.entries = [entry, {"Type": "system.backupcompleted", "Severity": "Info", "Name": "Backup"}]

    assert len(await activity.get_activity_logs(db_session)) == 2


@pytest.mark.asyncio
async def test_an_episode_without_a_number_keeps_its_name(db_session, emby):
    emby.items = [{**EPISODE, "IndexNumber": None}]
    emby.entries = [_entry("episode")]

    assert (await _feed(db_session))[0]["media"] == "Test Show - Test Episode"

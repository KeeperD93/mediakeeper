"""What is being watched right now, on the Statistics page: a card for each player."""
import pytest
from sqlalchemy import update

from models.portal.profile import UserProfile
from models.settings import Setting
from tests._answering_services import (  # noqa: F401 -- fixture
    each_failure,
    services,
)
from tests._portal_profile_helpers import make_portal_user

SECOND = 10_000_000
HOUR = 3600 * SECOND
FILE = [
    {"Index": 0, "Type": "Video", "Codec": "hevc", "Height": 2160, "Width": 3840, "BitRate": 18_400_000},
    {"Index": 1, "Type": "Audio", "Codec": "eac3", "Language": "fre", "Channels": 6, "BitRate": 640_000, "IsDefault": True},
    {"Index": 2, "Type": "Subtitle", "Codec": "subrip", "Language": "eng"},
]


def _session(user: str = "alice", *, at: int = HOUR // 2, paused: bool = False, playing: dict | None = None, **more) -> dict:
    """Half an hour into a film of two hours."""
    return {
        "Id": f"p-{user}", "UserId": f"u-{user}", "UserName": user, "Client": "Test Player", "ApplicationVersion": "1.2.3",
        "DeviceName": "Test TV", "RemoteEndPoint": "192.0.2.1",
        "NowPlayingItem": {
            "Id": "f1", "Type": "Movie", "Name": "Test Movie", "RunTimeTicks": 2 * HOUR, "Container": "mkv", "MediaStreams": FILE,
            **(playing or {}),
        },
        "PlayState": {"PositionTicks": at, "IsPaused": paused}, **more,
    }


async def _cards(client) -> list[dict]:
    answer = await client.get("/api/stats/sessions/detailed")
    assert answer.status_code == 200
    return answer.json()


def _read(card: dict, *fields: str) -> tuple:
    return tuple(card[field] for field in fields)


async def test_a_card_tells_who_watches_what_and_where(services, authed_client):
    services.gives["/Sessions"] = [_session()]
    [card] = await _cards(authed_client)
    assert _read(card, "user", "device", "client", "client_version", "ip") == ("alice", "Test TV", "Test Player", "1.2.3", "192.0.2.1")
    assert _read(card, "media", "media_type", "series", "episode") == ("Test Movie", "Movie", "", "")
    assert _read(card, "thumb_url", "backdrop_url") == ("/api/emby/image/f1", "/api/emby/image/f1?type=Backdrop")
    assert _read(card, "progress", "position", "duration", "eta") == (25.0, "0:30:00", "2:00:00", "01:30")
    assert _read(card, "container", "video_codec", "video_height", "video_width", "video_bitrate") == ("mkv", "HEVC", 2160, 3840, 18.4)
    assert _read(card, "audio_codec", "audio_channels", "audio_bitrate", "audio_language") == ("EAC3", 6, 640.0, "fre")
    assert _read(card, "subtitle_language", "subtitle_codec") == ("", "")  # the file holds some, nobody shows them


async def test_a_wide_film_bears_the_definition_it_is_sold_under(services, authed_client):
    session = _session()
    next(track for track in session["NowPlayingItem"]["MediaStreams"] if track["Type"] == "Video")["Height"] = 1600
    services.gives["/Sessions"] = [session]
    [card] = await _cards(authed_client)
    assert _read(card, "video_height", "video_width") == (2160, 3840)


async def test_an_episode_bears_the_picture_of_its_series(services, authed_client):
    story = {"Id": "e5", "Type": "Episode", "Name": "Story", "SeriesId": "s1", "SeriesName": "Test Show", "ParentIndexNumber": 2, "IndexNumber": 5}
    services.gives["/Sessions"] = [_session(playing=story)]
    [card] = await _cards(authed_client)
    assert _read(card, "media", "series", "episode", "thumb_url") == ("Story", "Test Show", "S02 - E05", "/api/emby/image/s1")


@pytest.mark.parametrize(("sent", "video", "audio", "container", "bitrate"), [
    ({}, "Direct", "Direct", "", 18.4),
    ({"IsVideoDirect": True, "IsAudioDirect": False, "Container": "ts", "Bitrate": 19_000_000}, "Direct", "Transcode", "ts", 19.0),
    ({"IsVideoDirect": False, "IsAudioDirect": False, "Container": "ts", "Bitrate": 4_000_000}, "Transcode", "Transcode", "ts", 4.0),
], ids=["as it is", "sound converted", "all converted"])
async def test_what_the_server_converts_for_the_player(services, authed_client, sent, video, audio, container, bitrate):
    services.gives["/Sessions"] = [_session(TranscodingInfo=sent) if sent else _session()]
    [card] = await _cards(authed_client)
    assert _read(card, "video_decision", "audio_decision", "transcode_container", "video_bitrate") == (video, audio, container, bitrate)


@pytest.mark.parametrize(("session", "shown"), [
    (_session(paused=True), (False, True, 25.0, "")),  # paused: nobody knows when it ends
    (_session(at=2 * HOUR - 65 * SECOND), (True, False, 99.1, "01:05")),
    (_session(at=2 * HOUR), (True, False, 100.0, "")),
    (_session(at=0), (True, False, 0.0, "02:00")),
    (_session(at=HOUR, playing={"RunTimeTicks": 0}), (True, False, 0, "")),  # a channel has no end
], ids=["paused", "the last minute", "over", "just begun", "a channel"])
async def test_how_far_it_is(services, authed_client, session, shown):
    services.gives["/Sessions"] = [session]
    [card] = await _cards(authed_client)
    assert _read(card, "is_playing", "is_paused", "progress", "eta") == shown


async def test_only_somebody_watching_something_has_a_card(services, authed_client):
    """Not a page left open, nor a player nobody signed in on, nor the music of a menu."""
    services.gives["/Sessions"] = [
        {"Id": "idle", "UserId": "u-bob", "UserName": "bob"}, _session(UserName=None), _session("carol"),
        _session(playing={"Type": "Theme"}), _session(playing={"ExtraType": "ThemeSong"}), _session(playing={"ExtraType": "ThemeVideo"}),
    ]
    assert [card["user"] for card in await _cards(authed_client)] == ["carol"]


async def test_a_member_bears_the_picture_and_the_rank_of_the_portal(services, authed_client, db_session):
    """The one sent there first, then the one of the media server. Somebody else has the latter and no rank."""
    for name, change in {"alice": {"level": 12, "avatar_custom_path": "alice.webp"}, "bob": {"level": 6}}.items():
        user, _ = await make_portal_user(db_session, username=name, emby_user_id=f"u-{name}")
        await db_session.execute(update(UserProfile).where(UserProfile.user_id == user.id).values(**change))
    await db_session.commit()
    services.gives["/Sessions"] = [_session(name) for name in ("alice", "bob", "carol")]
    assert [_read(card, "user", "level", "tier", "avatar_url") for card in await _cards(authed_client)] == [
        ("alice", 12, "gold", "/api/portal/avatars/alice.webp"), ("bob", 6, "silver", "/api/emby/user-image/u-bob"),
        ("carol", 1, "bronze", "/api/emby/user-image/u-carol"),
    ]


@each_failure
async def test_a_media_server_that_fails_shows_no_card(services, authed_client, failure):
    services.gives["/Sessions"] = failure
    assert await _cards(authed_client) == []


@pytest.mark.parametrize("missing", ["emby.enabled", "emby.url", "emby.api_key"])
async def test_without_a_media_server_nobody_is_asked(services, authed_client, db_session, missing):
    await db_session.execute(update(Setting).where(Setting.key == missing).values(value=""))
    await db_session.commit()
    assert await _cards(authed_client) == []
    assert services.asked == []

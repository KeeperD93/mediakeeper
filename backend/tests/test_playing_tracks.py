"""The language of a play is that of the track heard, and of the subtitles on screen: a file
holds many of both."""
from datetime import timedelta
from unittest.mock import patch

import httpx
import pytest

from services.emby.streams import (
    language_heard,
    language_of_track,
    playing_audio,
    playing_subtitle,
)
from services.stats_aggregator import sessions as live
from tests._watch_measurement_helpers import STEP, T0, emby_session, poll, rows

FILE = [
    {"Index": 0, "Type": "Video", "Codec": "h264"},
    {"Index": 1, "Type": "Audio", "Codec": "aac", "Language": "fre"},
    {"Index": 2, "Type": "Audio", "Codec": "ac3", "Language": "eng", "IsDefault": True},
    {"Index": 3, "Type": "Subtitle", "Codec": "srt", "Language": "fre"},
    {"Index": 4, "Type": "Subtitle", "Codec": "srt", "Language": "spa"},
    {"Index": 5, "Type": "Audio", "Codec": "opus"},
]


def _playing(session: dict, audio=None, subtitle=None) -> dict:
    """The same session, telling the index of its tracks; ``None`` for one it does not name."""
    session["NowPlayingItem"]["MediaStreams"] = FILE
    named = {"AudioStreamIndex": audio, "SubtitleStreamIndex": subtitle}
    session["PlayState"] |= {key: index for key, index in named.items() if index is not None}
    return session


@pytest.mark.parametrize(("audio", "subtitle", "heard", "read"), [
    (1, 4, "fre", "spa"),
    (2, -1, "eng", None),  # -1: turned off
    (None, None, None, None),  # named none: any of them may be playing
    (9, 9, None, None),  # not one of this file
    (4, 1, None, None),  # of another kind
])
def test_the_tracks_the_player_names(audio, subtitle, heard, read):
    session = _playing(emby_session(at=T0, position_s=5), audio, subtitle)
    assert language_heard(session) == heard
    assert language_of_track(playing_subtitle(session)) == read


@pytest.mark.parametrize(("tracks", "heard"), [
    ([{"Language": "fre"}, {"Language": "fre", "IsDefault": True}], "fre"),  # certain whichever it is
    ([{"Language": "fre"}, {}], None),
    ([{"DisplayLanguage": "French"}], "French"),
    ([], None),
])
def test_a_player_that_names_no_track(tracks, heard):
    session = emby_session(at=T0, position_s=5)
    session["NowPlayingItem"]["MediaStreams"] = [{"Index": n, "Type": "Audio", **track} for n, track in enumerate(tracks)]
    assert language_heard(session) == heard
    if tracks:
        session["PlayState"]["AudioStreamIndex"] = 0  # The first track of all is one like another.
        assert playing_audio(session) == session["NowPlayingItem"]["MediaStreams"][0]


def test_the_default_track_stands_for_the_picture_of_the_file_only():
    session = _playing(emby_session(at=T0, position_s=5))
    assert playing_audio(session)["Language"] == "eng"
    session["NowPlayingItem"]["MediaStreams"] = None
    assert (playing_audio(session), playing_subtitle(session)) == ({}, {})


async def test_a_play_follows_the_tracks_until_its_end(db_session):
    """Started in French, then heard in English with Spanish subtitles, off for the credits."""
    for n, (audio, subtitle) in enumerate([(1, -1), (2, -1), (2, 4), (2, -1), (5, -1)]):
        at = T0 + n * STEP
        await poll(db_session, at, _playing(emby_session(at=at, position_s=5 * (n + 1)), audio, subtitle))
        if n == 0:
            [row] = await rows(db_session)
            assert (row.audio_language, row.audio_codec, row.subtitle_language) == ("fre", "AAC", None)

    [row] = await rows(db_session)
    # The last track names no language: the one heard before it stays. Its codec is its own.
    assert (row.audio_language, row.audio_codec, row.subtitle_language) == ("eng", "OPUS", "spa")


async def test_a_track_tried_over_the_credits_changes_nothing(db_session):
    """Watched to the end in French; English tried once the title counts."""
    runtime, at = 600, T0
    for n in range(runtime // 5 - 1):
        at = T0 + n * STEP
        audio = 1 if 5 * n < 0.95 * runtime else 2
        await poll(db_session, at, _playing(emby_session(at=at, position_s=5 * (n + 1), runtime_s=runtime), audio))
    [row] = await rows(db_session)
    assert row.completed_at is not None
    assert row.audio_language == "fre"


async def test_a_track_named_after_the_end_is_the_one_heard(db_session):
    """Resumed a few seconds before its end: the title counts before the player names its tracks."""
    for n, (audio, subtitle) in enumerate([(None, None), (1, 4), (2, 4)]):
        at = T0 + n * STEP
        await poll(db_session, at, _playing(emby_session(at=at, position_s=5 * (n + 1)), audio, subtitle))
        [row] = await rows(db_session)
        row.completed_at = T0
        await db_session.commit()
    assert (row.audio_language, row.audio_codec, row.subtitle_language) == ("fre", "AAC", None)


@pytest.mark.parametrize(("audio", "counted", "kept"), [
    (2, False, ("eng", "Test.mkv")),
    (None, False, (None, "Test.mkv")),
    (2, True, ("fre", None)),
], ids=["heard in English", "nobody says", "over already"])
async def test_a_play_opened_by_an_older_version(db_session, audio, counted, kept):
    """It bears the language of the first track, and no file name: with one, that language was heard."""
    await poll(db_session, T0, _playing(emby_session(at=T0, position_s=5), 1))
    [row] = await rows(db_session)
    row.completed_at = T0 if counted else None
    await db_session.commit()
    later = T0 + STEP
    await poll(db_session, later, _playing(emby_session(at=later, position_s=10), audio), file_name="Test.mkv")
    [row] = await rows(db_session)
    assert (row.audio_language, row.file_name) == kept


@pytest.mark.parametrize(("subtitle", "read"), [(-1, None), (None, None), (4, "spa")])
async def test_subtitles_noted_by_an_older_version_were_not_on_screen(db_session, subtitle, read):
    """It noted the first ones of the file, whoever read them."""
    await poll(db_session, T0, _playing(emby_session(at=T0, position_s=5), 1))
    [row] = await rows(db_session)
    row.subtitle_language = "fre"
    await db_session.commit()
    later = T0 + STEP
    await poll(db_session, later, _playing(emby_session(at=later, position_s=10), 1, subtitle), file_name="Test.mkv")
    [row] = await rows(db_session)
    assert (row.subtitle_language, row.file_name) == (read, "Test.mkv")


async def test_a_paused_player_changes_nothing(db_session):
    await poll(db_session, T0, _playing(emby_session(at=T0, position_s=5), 1))
    later = T0 + timedelta(seconds=5)
    await poll(db_session, later, _playing(emby_session(at=later, position_s=5, paused=True), 2, 4))
    [row] = await rows(db_session)
    assert (row.audio_language, row.subtitle_language) == ("fre", None)


async def test_the_live_card_shows_the_tracks_in_use(db_session):
    session = _playing(emby_session(at=T0, position_s=5), 1, 4)

    def answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=[session])

    async def source(_db):
        return {"source": "emby", "url": "http://emby.test", "api_key": "k"}

    async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as client:
        with patch.object(live, "get_active_media_source", source), patch.object(live, "get_internal_client", lambda: client):
            [card] = await live.get_detailed_sessions(db_session)
    assert (card["audio_language"], card["audio_codec"], card["subtitle_language"]) == ("fre", "AAC", "spa")

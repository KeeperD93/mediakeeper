"""The language of a play is that of the track heard, and of the subtitles on screen: a file
holds many of both."""
from datetime import timedelta
from unittest.mock import patch

import httpx
import pytest

from services.emby.streams import language_of_track, playing_audio, playing_subtitle
from services.stats_aggregator import sessions as live
from tests._watch_measurement_helpers import STEP, T0, emby_session, poll, rows

FILE = [
    {"Index": 0, "Type": "Video", "Codec": "h264"},
    {"Index": 1, "Type": "Audio", "Codec": "aac", "Language": "fre"},
    {"Index": 2, "Type": "Audio", "Codec": "ac3", "Language": "eng", "IsDefault": True},
    {"Index": 3, "Type": "Subtitle", "Codec": "srt", "Language": "fre"},
    {"Index": 4, "Type": "Subtitle", "Codec": "srt", "Language": "spa"},
    {"Index": 5, "Type": "Audio", "Codec": "aac"},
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
    (None, None, "eng", None),  # an application that names none plays the default track
    (9, 9, "eng", None),  # not one of this file
    (4, 1, "eng", None),  # of another kind
])
def test_the_tracks_the_player_names(audio, subtitle, heard, read):
    session = _playing(emby_session(at=T0, position_s=5), audio, subtitle)
    assert language_of_track(playing_audio(session)) == heard
    assert language_of_track(playing_subtitle(session)) == read


def test_a_file_without_a_default_track_or_without_any():
    session = _playing(emby_session(at=T0, position_s=5))
    session["NowPlayingItem"]["MediaStreams"] = [{**track, "IsDefault": False} for track in FILE]
    assert language_of_track(playing_audio(session)) == "fre"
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
    # The last track names no language: the one heard before it stays.
    assert (row.audio_language, row.subtitle_language) == ("eng", "spa")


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

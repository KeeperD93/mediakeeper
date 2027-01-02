"""The plays of an older version bear the language of the first track of their file: which were heard
in it for certain, asked once to the media server."""
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select, update

from models.playback_stats import PlaybackSession
from services.portal.achievements import check_all_achievements, seed_achievements
from services.stats_aggregator import (
    _media_server,
    _waits,
    certain_languages,
    settle_certain_languages,
)
from tests._play_titles_helpers import (
    EMBY,
    HOUR,
    TICK,
    a_server,
    an_import,
    by_key,
)
from tests._portal_profile_helpers import make_portal_user
from tests._stats_recreated_helpers import _client, _run
from tests._watch_measurement_helpers import STEP, T0, emby_session, poll, rows

FILM = 2 * HOUR


def _version(*languages: str | None, bitrate: int = 8_000_000, height: int = 1080, width: int = 1920, **fields) -> dict:
    """A file with one audio track per language."""
    return {
        "RunTimeTicks": FILM, "Bitrate": bitrate,
        "MediaStreams": [
            {"Type": "Video", "Codec": "h264", "Width": width, "Height": height},
            *({"Type": "Audio", "Codec": "ac3", "Language": language} for language in languages),
            {"Type": "Subtitle", "Codec": "srt", "Language": "spa"},
        ], **fields,
    }


def _title(item_id: str, *versions: dict) -> dict:
    return {"Id": item_id, "Type": "Movie", "MediaSources": list(versions)}


def _play(key: str, item_id: str = "MOVIE-1", **fields) -> PlaybackSession:
    """Watched in the published version, from the file ``_version("fre")`` describes."""
    return PlaybackSession(**{
        "session_key": key, "user_id": "u1", "user_name": "Alice", "item_id": item_id, "item_name": "Test Movie",
        "item_type": "Movie", "started_at": datetime(2026, 1, 1, 20, tzinfo=UTC), "is_active": False,
        "audio_language": "fre", "duration_ticks": FILM, "bitrate": 8_000_000,
        "resolution": "1080p", "video_codec": "H264", "audio_codec": "AC3", **fields,
    })


async def _settle(db, server) -> dict:
    config = AsyncMock(return_value=(EMBY["url"], EMBY["api_key"]))
    with patch.object(certain_languages, "_get_emby_config", config), \
         patch.object(_media_server, "get_internal_client", return_value=server):
        return await settle_certain_languages(db)


async def _verdicts(db) -> dict[str, bool | None]:
    return await by_key(db, PlaybackSession.language_certain)


@pytest.mark.asyncio
@pytest.mark.parametrize(("versions", "certain"), [
    ([_version("fre")], True),
    ([_version("fre", "fra", "fr-FR")], True),
    ([_version("fre", "eng")], False),
    ([_version("fre", None)], False),  # an unnamed track may be anything
    ([_version("eng")], False),
    ([_version()], False),
    ([], False),
    # The play names the version picked: the one that played may have lost its English since.
    ([_version("fre"), _version("fre", bitrate=20_000_000, height=2160)], False),
], ids=["one", "one spelled three ways", "two", "unnamed", "another", "silent", "no file", "versions"])
async def test_a_language_is_certain_when_the_title_holds_no_other(db_session, versions, certain):
    db_session.add(_play("k"))
    await db_session.commit()

    await _settle(db_session, a_server([_title("MOVIE-1", *versions)]))

    assert await _verdicts(db_session) == {"k": certain}


@pytest.mark.asyncio
async def test_a_wide_film_is_known_by_what_an_older_version_called_it(db_session):
    """It read the height alone: 800 lines, "720p"."""
    db_session.add_all([_play("then", resolution="720p"), _play("other file", resolution="1080p")])
    await db_session.commit()

    await _settle(db_session, a_server([_title("MOVIE-1", _version("fre", height=800))]))

    assert await _verdicts(db_session) == {"then": True, "other file": False}


@pytest.mark.asyncio
@pytest.mark.parametrize(("played", "held"), [
    # The English track was taken out since: same picture, same length, fewer bits.
    ({"bitrate": 8_640_000}, {}),
    ({"duration_ticks": FILM + 1}, {}),
    # Another version played, gone since: the play bears the bitrate of the one picked.
    ({"resolution": "4K"}, {}),
    ({"video_codec": "HEVC"}, {}),
    ({"audio_codec": "DTS"}, {}),
    # Nothing to compare, on either side.
    ({"bitrate": None}, {"Bitrate": None}),
    ({"duration_ticks": 0}, {"RunTimeTicks": 0}),
])
async def test_another_file_than_the_one_played_proves_nothing(db_session, played, held):
    db_session.add_all([_play("k", **played), _play("the file held")])
    await db_session.commit()

    await _settle(db_session, a_server([_title("MOVIE-1", _version("fre", **held))]))

    assert await _verdicts(db_session) == {"k": False, "the file held": not held}


@pytest.mark.asyncio
async def test_only_the_plays_in_doubt_are_asked_about(db_session):
    db_session.add_all([
        _play("in doubt"),
        _play("recorded since", "MOVIE-2", file_name="Test Movie.mkv"),
        _play("still playing", "MOVIE-3", is_active=True),
        _play("music", "SONG-1", item_type="Audio"),
        _play("no language", "MOVIE-4", audio_language=None),
        an_import("elsewhere", "MOVIE-5"),
    ])
    await db_session.commit()
    server = a_server([_title("MOVIE-1", _version("fre"))])

    result = await _settle(db_session, server)

    [call] = server.get.await_args_list
    assert call.kwargs["params"] == {"Ids": "MOVIE-1", "Fields": "MediaSources,AlternateMediaSources"}
    assert result == {"titles": 1, "answered": 1, "certain": 1, "in_doubt": 0, "calls": 1}
    assert {key for key, certain in (await _verdicts(db_session)).items() if certain is not None} == {"in doubt"}


@pytest.mark.asyncio
async def test_a_title_is_asked_about_once_gone_or_not(db_session):
    db_session.add_all([_play("one"), _play("two", "MOVIE-2"), _play("gone", "MOVIE-3")])
    await db_session.commit()
    server = a_server([_title("MOVIE-1", _version("fre")), _title("MOVIE-2", _version("fre", "eng"))])

    assert (await _settle(db_session, server))["calls"] == 1
    assert await _verdicts(db_session) == {"one": True, "two": False, "gone": False}

    # The English track is gone, and the lost film is back: too late to say what was heard.
    later = a_server([_title(f"MOVIE-{n}", _version("fre")) for n in (1, 2, 3)])
    assert await _settle(db_session, later) == {"titles": 0, "answered": 0, "certain": 0, "in_doubt": 0, "calls": 0}
    assert await _verdicts(db_session) == {"one": True, "two": False, "gone": False}


@pytest.mark.asyncio
@pytest.mark.parametrize(("trouble", "calls", "settled"), [
    ({"fail_from": 1}, 1, 0),
    ({"fail_from": 3}, 3, 2),  # each call would wait for the timeout
    ({"status": 503}, 5, 0),
    ({"status": 500, "refused": {2}}, 9, 7),  # a title it cannot tell of, and whether it still answers
])
async def test_what_the_server_does_not_answer_for_waits_for_the_next_pass(db_session, monkeypatch, trouble, calls, settled):
    monkeypatch.setattr(certain_languages, "BATCH_SIZE", 1)
    db_session.add_all([_play(f"k{n}", f"MOVIE-{n}") for n in range(8)])
    await db_session.commit()
    held = [_title(f"MOVIE-{n}", _version("fre")) for n in range(8)]

    result = await _settle(db_session, a_server(held, **trouble))

    assert (result["calls"], result["certain"], result["in_doubt"]) == (calls, settled, 0)
    assert sorted((await _verdicts(db_session)).values(), key=bool) == [None] * (8 - settled) + [True] * settled
    _waits._until.clear()  # a title refused alone waits a day
    assert (await _settle(db_session, a_server(held)))["certain"] == 8 - settled


@pytest.mark.asyncio
@pytest.mark.parametrize("answer", [{"Message": "Starting up"}, {"Items": None}, None])
async def test_an_answer_without_any_list_is_no_answer(db_session, answer):
    """Read as « none of these titles », it would leave every play in doubt for good."""
    db_session.add(_play("k"))
    await db_session.commit()
    response = SimpleNamespace(status_code=200, json=lambda: answer)

    await _settle(db_session, SimpleNamespace(get=AsyncMock(return_value=response)))

    assert await _verdicts(db_session) == {"k": None}


@pytest.mark.asyncio
async def test_no_connection_is_held_while_the_server_answers(db_session, monkeypatch):
    monkeypatch.setattr(certain_languages, "BATCH_SIZE", 1)
    db_session.add_all([_play("one"), _play("two", "MOVIE-2")])
    await db_session.commit()
    server, held = a_server([_title("MOVIE-1", _version("fre"))]), []
    answer = server.get.side_effect

    async def get(*args, **kwargs):
        held.append(db_session.in_transaction())
        return await answer(*args, **kwargs)

    server.get.side_effect = get
    await _settle(db_session, server)

    assert held == [False, False]


@pytest.mark.asyncio
async def test_a_play_is_judged_on_what_it_is_once_the_answer_comes(db_session):
    """Its title was moved onto another id meanwhile: this answer says nothing of it any more."""
    db_session.add_all([_play("moved"), _play("stays")])
    await db_session.commit()
    server = a_server([_title("MOVIE-1", _version("fre"))])
    answer = server.get.side_effect

    async def get(*args, **kwargs):
        await db_session.execute(update(PlaybackSession).where(PlaybackSession.session_key == "moved").values(item_id="MOVIE-9"))
        await db_session.commit()
        return await answer(*args, **kwargs)

    server.get.side_effect = get
    await _settle(db_session, server)

    assert await _verdicts(db_session) == {"moved": None, "stays": True}


@pytest.mark.asyncio
async def test_a_play_the_collector_recorded_is_recognised(db_session):
    """What it reads of a session is what the server says of the file: those of the picture and of the sound included."""
    file = _version("jpn", "jpn")
    for n in range(3):
        at = T0 + n * STEP
        session = emby_session(at=at, position_s=5 * (n + 1), runtime_s=FILM // TICK)
        session["NowPlayingItem"] |= {key: file[key] for key in ("Bitrate", "MediaStreams")}
        await poll(db_session, at, session)
    await poll(db_session, T0 + 3 * STEP)
    [play] = await rows(db_session)
    assert (play.is_active, play.audio_language, play.file_name) == (False, "jpn", None)

    await _settle(db_session, a_server([_title(play.item_id, file)]))

    assert list((await _verdicts(db_session)).values()) == [True]


@pytest.mark.asyncio
async def test_a_certain_play_counts_for_the_trophies_on_languages(db_session):
    """Six films, six languages noted: three hold a second track, which may have been the one heard."""
    alice, _ = await make_portal_user(db_session, username="alice")
    await seed_achievements(db_session)
    films = [(f"MOVIE-{n}", (code,) if n < 3 else (code, "fre")) for n, code in enumerate(("fre", "eng", "jpn", "ger", "spa", "ita"))]
    db_session.add_all([
        _play(item_id, item_id, user_id="emby-alice", user_name="alice", audio_language=languages[0], completed_at=T0)
        for item_id, languages in films
    ])
    await db_session.commit()

    async def unlocked() -> set[str]:
        return {unlock["achievement_id"] for unlock in await check_all_achievements(db_session, alice.id)}

    assert "globe_trotter_1" not in await unlocked()
    await _settle(db_session, a_server([_title(item_id, _version(*languages)) for item_id, languages in films]))
    earned = await unlocked()
    assert "globe_trotter_1" in earned
    assert "globe_trotter_2" not in earned  # five languages


@pytest.mark.asyncio
async def test_without_a_media_server_nothing_is_asked(db_session):
    assert await settle_certain_languages(db_session) == {"error": "no_active_media_source"}


@pytest.mark.asyncio
async def test_a_title_the_server_recreated_is_asked_about_again(db_session):
    """A server installed again knew none of the former ids. What was certain stays so."""
    db_session.add_all([_play("gone", "old-1"), _play("sure", "old-1", language_certain=True)])
    await db_session.commit()
    await _settle(db_session, a_server(episodes={"emby.test": [{"Id": "other"}]}))  # it holds something else
    assert await _verdicts(db_session) == {"gone": False, "sure": True}

    movie = {"Id": "new-1", "Name": "Test Movie", "RunTimeTicks": FILM}
    assert (await _run(db_session, _client(alive=("new-1",), movies=[movie]), apply=True))["applied"] is True
    assert set((await db_session.execute(select(PlaybackSession.item_id))).scalars()) == {"new-1"}
    assert await _verdicts(db_session) == {"gone": None, "sure": True}

    await _settle(db_session, a_server([_title("new-1", _version("fre"))]))
    assert await _verdicts(db_session) == {"gone": True, "sure": True}


def _holding(*items: dict):
    """A media server that holds ``items`` and nothing else, whatever it is asked."""
    async def get(_url, params, **_kwargs):
        asked = params["Ids"].split(",") if "Ids" in params else None
        held = [item for item in items if asked is None or item["Id"] in asked]
        return SimpleNamespace(status_code=200, json=lambda: {"Items": held})

    return SimpleNamespace(get=AsyncMock(side_effect=get))


@pytest.mark.asyncio
async def test_a_play_moved_before_its_verdict_is_written_is_asked_about_again(db_session, monkeypatch):
    """An administrator relinks the history at that very moment: the former id is gone, not the title."""
    db_session.add(_play("k", "old-1"))
    await db_session.commit()
    connection = db_session.connection

    async def moved_first():
        await db_session.execute(update(PlaybackSession).values(item_id="new-1"))
        return await connection()

    monkeypatch.setattr(db_session, "connection", moved_first)
    await _settle(db_session, _holding(_title("new-1", _version("fre"))))

    assert await _verdicts(db_session) == {"k": None}


@pytest.mark.asyncio
async def test_a_server_that_holds_nothing_says_nothing_of_the_titles(db_session):
    """New, or not restored yet. One that holds other titles did lose this one."""
    db_session.add(_play("k"))
    await db_session.commit()

    await _settle(db_session, _holding())
    assert await _verdicts(db_session) == {"k": None}
    await _settle(db_session, _holding(_title("MOVIE-2", _version("fre"))))
    assert await _verdicts(db_session) == {"k": False}


@pytest.mark.asyncio
async def test_the_sound_compared_is_the_one_of_the_first_track(db_session):
    """Two French tracks: an older version noted the format of the first one, whichever was heard."""
    file = _version("fre", "fre")
    file["MediaStreams"][1]["Codec"] = "dts"
    db_session.add_all([_play("the first", audio_codec="DTS"), _play("the second", audio_codec="AC3")])
    await db_session.commit()

    await _settle(db_session, a_server([_title("MOVIE-1", file)]))

    assert await _verdicts(db_session) == {"the first": True, "the second": False}

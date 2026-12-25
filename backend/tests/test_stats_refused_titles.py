"""One title the media server cannot tell of holds back no other, and a server in trouble is not
asked over and over: what both passes that complete the history share."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
import pytest

from models.playback_stats import PlaybackSession
from services.stats_aggregator import (
    _media_server,
    _waits,
    certain_languages,
    settle_certain_languages,
)
from tests._play_titles_helpers import (
    EMBY,
    EPISODE,
    HOUR,
    a_server,
    an_episode,
    an_import,
    by_key,
    repair,
)

FILE = {
    "RunTimeTicks": HOUR, "Bitrate": 8_000_000,
    "MediaStreams": [{"Type": "Video", "Codec": "h264", "Height": 1080}, {"Type": "Audio", "Codec": "ac3", "Language": "fre"}],
}
HALTS = {
    "an error": 500,
    "no answer in time": httpx.ReadTimeout("slow"),
    "the line cut": httpx.RemoteProtocolError("cut"),
    "the line cut short": httpx.ReadError("reset"),
    "an answer nobody can unpack": httpx.DecodingError("not gzip"),
    "half an answer": ValueError("Unterminated string"),
}


def _films(count: int, start: int = 0) -> list[PlaybackSession]:
    return [PlaybackSession(
        session_key=f"k{n:03}", user_id="u1", user_name="Alice", item_id=f"MOVIE-{n:03}", item_name="Test Movie",
        item_type="Movie", is_active=False, audio_language="fre", duration_ticks=HOUR, bitrate=8_000_000,
        resolution="1080p", video_codec="H264", audio_codec="AC3",
    ) for n in range(start, start + count)]


def _server(refused=(), halt=500, *, any_title=None, sheet=None):
    """Holds every title and says ``halt`` as soon as a question names one of ``refused`` (``None``:
    whatever the title), and to the question that names none when ``any_title`` is given too."""
    asked: list[list[str]] = []

    def answer(outcome, items):
        if isinstance(outcome, httpx.HTTPError):
            raise outcome
        if isinstance(outcome, ValueError):
            def cut():
                raise outcome
            return SimpleNamespace(status_code=200, json=cut)
        return SimpleNamespace(status_code=outcome, json=lambda: {"Items": items})

    async def get(_url, params, **_kwargs):
        ids = params["Ids"].split(",") if "Ids" in params else []
        asked.append(ids)
        if not ids:
            return answer(any_title or 200, [{"Id": "any"}])
        stuck = refused is None or any(item_id in refused for item_id in ids)
        return answer(halt if stuck else 200, [{"Id": item_id, **(sheet or {"MediaSources": [FILE]})} for item_id in ids])

    return SimpleNamespace(get=AsyncMock(side_effect=get), asked=asked)


async def _settle(db, server) -> dict:
    config = AsyncMock(return_value=(EMBY["url"], EMBY["api_key"]))
    with patch.object(certain_languages, "_get_emby_config", config), \
         patch.object(_media_server, "get_internal_client", return_value=server):
        return await settle_certain_languages(db)


async def _unsettled(db) -> list[str]:
    return sorted(key for key, certain in (await by_key(db, PlaybackSession.language_certain)).items() if certain is None)


@pytest.mark.asyncio
async def test_the_languages_are_asked_of_a_few_titles_at_once(db_session):
    """Their files take the server far longer to describe than their names."""
    db_session.add_all(_films(60))
    await db_session.commit()
    server = _server()

    assert (await _settle(db_session, server))["certain"] == 60
    assert [len(ids) for ids in server.asked] == [25, 25, 10]


@pytest.mark.asyncio
async def test_a_server_silent_on_every_title_is_not_waited_for_all_along(db_session):
    """It answers the question that names none, so it never stays silent twice in a row: each
    silence lasts half a minute."""
    db_session.add_all(_films(300))
    await db_session.commit()
    server = _server(None, httpx.ReadTimeout("slow"))

    await _settle(db_session, server)

    assert len([ids for ids in server.asked if ids]) == 8


@pytest.mark.asyncio
@pytest.mark.parametrize("halt", HALTS.values(), ids=HALTS.keys())
@pytest.mark.parametrize("stuck", [0, 24, 37, 59], ids=["first", "end of a batch", "middle", "last"])
async def test_a_title_the_server_cannot_tell_of_holds_back_no_other(db_session, caplog, halt, stuck):
    db_session.add_all(_films(60))
    await db_session.commit()
    server = _server({f"MOVIE-{stuck:03}"}, halt)

    result = await _settle(db_session, server)

    assert (result["answered"], result["certain"]) == (59, 59)
    assert await _unsettled(db_session) == [f"k{stuck:03}"]
    # The three batches, then at each cut two halves and a question the server does answer.
    assert result["calls"] == len(server.asked) <= 3 + 3 * 6
    assert [record.levelname for record in caplog.records if "media server" in record.getMessage()] == ["WARNING"]


@pytest.mark.asyncio
async def test_a_title_refused_alone_is_asked_about_again_a_day_later(db_session, monkeypatch):
    now = 1_000_000.0
    monkeypatch.setattr(_waits, "time", SimpleNamespace(monotonic=lambda: now))
    db_session.add_all(_films(3))
    await db_session.commit()
    await _settle(db_session, _server({"MOVIE-001"}))
    assert await _unsettled(db_session) == ["k001"]

    healed = _server()
    now += 23 * 3600
    assert (await _settle(db_session, healed))["calls"] == 0
    now += 3600
    assert (await _settle(db_session, healed))["certain"] == 1
    assert healed.asked == [["MOVIE-001"]]


@pytest.mark.asyncio
async def test_a_title_refused_to_one_pass_is_still_asked_about_by_the_other(db_session):
    """The server can fail to describe its files, and know what series it is of."""
    db_session.add(an_episode("k", "EP-1", audio_language="fre", is_active=False))
    await db_session.commit()
    refusing = _server({"EP-1"})
    await _settle(db_session, refusing)
    assert ["EP-1"] in refusing.asked

    await repair(db_session, _server(sheet=EPISODE))

    assert await by_key(db_session, PlaybackSession.series_id) == {"k": "SERIES-1"}


@pytest.mark.asyncio
async def test_many_titles_refused_are_worked_through_a_few_at_a_time(db_session):
    """Forty of them come before the only ones the server can tell of."""
    db_session.add_all(_films(45))
    await db_session.commit()
    refused = {f"MOVIE-{n:03}" for n in range(40)}

    calls = [(await _settle(db_session, _server(refused)))["calls"] for _ in range(8)]

    assert max(calls) <= 3 * 20
    assert calls[-1] == 0
    assert await _unsettled(db_session) == [f"k{n:03}" for n in range(40)]


@pytest.mark.asyncio
@pytest.mark.parametrize(("halt", "calls"), [
    (401, 5), (503, 5), (ValueError("<html>"), 5),
    (httpx.ReadTimeout("slow"), 2),  # each one takes the whole delay
    (httpx.ConnectError("off"), 1), (httpx.ConnectTimeout("off"), 1),
])
async def test_a_server_in_trouble_is_left_alone_and_no_title_blamed(db_session, halt, calls):
    db_session.add_all(_films(200))
    await db_session.commit()

    assert (await _settle(db_session, _server(None, halt, any_title=halt)))["calls"] == calls
    assert len(await _unsettled(db_session)) == 200
    assert (await _settle(db_session, _server()))["certain"] == 200


@pytest.mark.asyncio
async def test_a_batch_refused_with_every_other_question_does_not_stop_the_next(db_session):
    """The one title the server shows to whoever names none can be the very one it chokes on."""
    db_session.add_all(_films(60))
    await db_session.commit()

    await _settle(db_session, _server({"MOVIE-000"}, any_title=500))

    assert await _unsettled(db_session) == [f"k{n:03}" for n in range(25)]


@pytest.mark.asyncio
async def test_the_series_of_the_other_episodes_are_learnt_too(db_session):
    """The pass that fills in the series asks for a hundred titles at once, the same way."""
    db_session.add_all([an_episode(f"k{n:03}", f"EP-{n:03}") for n in range(120)])
    await db_session.commit()

    await repair(db_session, _server({"EP-042"}, sheet=EPISODE))

    series = await by_key(db_session, PlaybackSession.series_id)
    assert series.pop("k042") is None
    assert set(series.values()) == {"SERIES-1"}


@pytest.mark.asyncio
async def test_too_many_titles_refused_leave_the_other_questions_of_the_pass(db_session):
    """An import can name a series in place of its episode: its episodes are asked for after the titles."""
    db_session.add_all([
        an_import("series", "A-SERIES", item_type="Episode", series_name="Test Series", item_name="An episode"),
        *(an_episode(f"k{n:03}", f"EP-{n:03}") for n in range(60)),
    ])
    await db_session.commit()
    server = a_server(
        [{"Id": "A-SERIES", "Type": "Series", "Name": "Test Series"}],
        episodes={"A-SERIES": [{"Name": "An episode", "RunTimeTicks": HOUR}]},
    )
    answer = server.get.side_effect

    async def get(url, params, **kwargs):
        stuck = "EP-" in params.get("Ids", "")
        return SimpleNamespace(status_code=500) if stuck else await answer(url, params, **kwargs)

    server.get.side_effect = get
    await repair(db_session, server)

    assert (await by_key(db_session, PlaybackSession.series_id))["js_series"] == "A-SERIES"
    assert (await by_key(db_session, PlaybackSession.runtime_ticks))["js_series"] == HOUR

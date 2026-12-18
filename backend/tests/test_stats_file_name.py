"""The file a play played: Emby lookup, cache, and what the collector keeps of it."""
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from services.stats_collector._cache import _item_file_cache
from services.stats_collector._file_name import (
    _basename,
    _fetch_file_name,
    _path_of,
    session_file_name,
)
from services.stats_collector.collect import collect_active_sessions
from tests._watch_measurement_helpers import T0, emby_session, poll, rows

GET_CLIENT = "services.stats_collector._file_name.get_internal_client"
EMBY = "http://emby.test"


@pytest.fixture(autouse=True)
def _clear_file_cache():
    """The file-name cache is module-global — isolate every test."""
    _item_file_cache.clear()
    yield
    _item_file_cache.clear()


def _fake_client(items, status_code=200):
    """Stand-in Emby client whose /Items call answers with ``items``."""
    res = SimpleNamespace(status_code=status_code, json=lambda: {"Items": items})
    return SimpleNamespace(get=AsyncMock(return_value=res))


def _item(path="/media/Films/Test Movie (2026)/Test.Movie.mkv"):
    return {"Id": "MOVIE-1", "MediaSources": [{"Path": path}]}


# ── _basename ───────────────────────────────────────────────────────────────

@pytest.mark.parametrize(("path", "expected"), [
    ("/media/Films/Test Movie/Test.Movie.mkv", "Test.Movie.mkv"),
    ("D:\\Medias\\Series\\Test Series\\S01E01.mkv", "S01E01.mkv"),
    ("/media/Films/Test Movie/", "Test Movie"),
    ("Test.Movie.mkv", "Test.Movie.mkv"),
    ("", ""),
    (None, ""),
])
def test_only_the_file_itself_is_kept(path, expected):
    """A folder rename changes everything but the last part: that is what we keep."""
    assert _basename(path) == expected


# ── _path_of ────────────────────────────────────────────────────────────────

def test_the_media_source_carries_the_path_of_what_is_played():
    assert _path_of({"MediaSources": [{"Path": "/a/b.mkv"}], "Path": "/other.mkv"}) == "/a/b.mkv"


def test_the_item_answers_when_it_has_no_media_source():
    assert _path_of({"Path": "/a/b.mkv"}) == "/a/b.mkv"
    assert _path_of({"MediaSources": [{}], "Path": "/a/b.mkv"}) == "/a/b.mkv"
    assert _path_of({}) == ""


# ── session_file_name ───────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_a_session_that_carries_its_path_costs_no_call():
    with patch(GET_CLIENT) as client:
        out = await session_file_name(_item(), "MOVIE-1", EMBY, "k")
    assert out == "Test.Movie.mkv"
    client.assert_not_called()


@pytest.mark.asyncio
async def test_emby_is_asked_for_the_file_the_session_does_not_name():
    client = _fake_client([_item()])
    with patch(GET_CLIENT, return_value=client):
        out = await session_file_name({"Id": "MOVIE-1"}, "MOVIE-1", EMBY, "k")
    assert out == "Test.Movie.mkv"


@pytest.mark.asyncio
async def test_a_title_is_read_from_emby_only_once():
    """Every play of one title shares the cached answer."""
    client = _fake_client([_item()])
    with patch(GET_CLIENT, return_value=client):
        first = await session_file_name({}, "MOVIE-1", EMBY, "k")
        second = await session_file_name({}, "MOVIE-1", EMBY, "k")
    assert (first, second) == ("Test.Movie.mkv", "Test.Movie.mkv")
    assert client.get.await_count == 1


@pytest.mark.asyncio
async def test_a_title_emby_reports_without_a_path_is_cached_as_such():
    """Emby answering "no path" is an answer: it must not be asked again."""
    client = _fake_client([{"Id": "MOVIE-1"}])
    with patch(GET_CLIENT, return_value=client):
        first = await session_file_name({}, "MOVIE-1", EMBY, "k")
        second = await session_file_name({}, "MOVIE-1", EMBY, "k")
    assert (first, second) == (None, None)
    assert client.get.await_count == 1
    assert _item_file_cache["MOVIE-1"] == ""


@pytest.mark.asyncio
async def test_a_failed_call_is_not_cached_and_is_retried():
    res_fail = SimpleNamespace(status_code=500, json=lambda: {})
    res_ok = SimpleNamespace(status_code=200, json=lambda: {"Items": [_item()]})
    client = SimpleNamespace(get=AsyncMock(side_effect=[res_fail, res_ok]))
    with patch(GET_CLIENT, return_value=client):
        first = await session_file_name({}, "MOVIE-1", EMBY, "k")
        second = await session_file_name({}, "MOVIE-1", EMBY, "k")
    assert (first, second) == (None, "Test.Movie.mkv")
    assert client.get.await_count == 2


@pytest.mark.asyncio
async def test_an_unreachable_emby_never_raises():
    client = SimpleNamespace(get=AsyncMock(side_effect=RuntimeError("connection refused")))
    with patch(GET_CLIENT, return_value=client):
        out = await session_file_name({}, "MOVIE-1", EMBY, "k")
    assert out is None
    assert "MOVIE-1" not in _item_file_cache


@pytest.mark.asyncio
async def test_nothing_is_asked_without_an_id_or_a_server():
    with patch(GET_CLIENT) as client:
        assert await session_file_name({}, "", EMBY, "k") is None
        assert await session_file_name({}, "MOVIE-1", "", "k") is None
    client.assert_not_called()


# ── _fetch_file_name ────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_fetch_asks_emby_for_the_path_of_that_item():
    client = _fake_client([_item()])
    with patch(GET_CLIENT, return_value=client):
        await _fetch_file_name("MOVIE-1", EMBY, "k")
    call = client.get.await_args
    assert call.args[0] == f"{EMBY}/Items"
    assert call.kwargs["params"] == {"Ids": "MOVIE-1", "Fields": "Path,MediaSources"}


@pytest.mark.asyncio
async def test_fetch_none_when_the_title_is_gone_from_emby():
    """An empty Items list is not "no path": the title itself is unknown."""
    with patch(GET_CLIENT, return_value=_fake_client([])):
        assert await _fetch_file_name("MOVIE-1", EMBY, "k") is None


# ── through the collector ───────────────────────────────────────────────────

async def _collect(db, at, *sessions, client) -> None:
    """One poll of the real collector, with only the media server standing in."""
    source = {"source": "emby", "url": EMBY, "api_key": "k"}
    with patch("services.stats_collector.collect.get_active_media_source", new=AsyncMock(return_value=source)), \
         patch("services.stats_collector.collect.get_raw_sessions", new=AsyncMock(return_value=list(sessions))), \
         patch("services.stats_collector.collect.fetch_stored_positions", new=AsyncMock(return_value={})), \
         patch("services.stats_collector.collect._session_library_name", new=AsyncMock(return_value="Films")), \
         patch("services.stats_collector.collect.pay_watch_xp", new=AsyncMock()), \
         patch("services.stats_collector.collect._after_rows_closed", new=AsyncMock()), \
         patch(GET_CLIENT, return_value=client):
        await collect_active_sessions(db, now=at)


@pytest.mark.asyncio
async def test_a_new_row_is_born_with_the_file_emby_reports(db_session):
    await _collect(db_session, T0, emby_session(at=T0, position_s=30), client=_fake_client([_item()]))
    assert [row.file_name for row in await rows(db_session)] == ["Test.Movie.mkv"]


@pytest.mark.asyncio
async def test_a_row_born_while_emby_was_mute_heals_on_a_later_poll(db_session):
    """The lookup failed when the row opened; the next measured poll retries."""
    res_fail = SimpleNamespace(status_code=500, json=lambda: {})
    res_ok = SimpleNamespace(status_code=200, json=lambda: {"Items": [_item()]})
    client = SimpleNamespace(get=AsyncMock(side_effect=[res_fail, res_ok]))

    await _collect(db_session, T0, emby_session(at=T0, position_s=30), client=client)
    assert [row.file_name for row in await rows(db_session)] == [None]

    later = T0 + timedelta(seconds=10)
    await _collect(db_session, later, emby_session(at=later, position_s=40), client=client)
    assert [row.file_name for row in await rows(db_session)] == ["Test.Movie.mkv"]


@pytest.mark.asyncio
async def test_a_server_that_names_no_file_leaves_the_column_empty(db_session):
    """Nothing to pair on later, and nothing made up now."""
    await poll(db_session, T0, emby_session(at=T0, position_s=30), file_name=None)
    assert [row.file_name for row in await rows(db_session)] == [None]

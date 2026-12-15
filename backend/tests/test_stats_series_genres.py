"""Genres an episode borrows from its series: Emby lookup, cache, and collector."""
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from services.stats_collector._cache import _series_genre_cache
from services.stats_collector._series_genres import _fetch_series_genres, episode_genres
from tests._watch_measurement_helpers import T0, emby_session, poll, rows

GET_CLIENT = "services.stats_collector._series_genres.get_internal_client"


@pytest.fixture(autouse=True)
def _clear_series_cache():
    """The series-genre cache is module-global — isolate every test."""
    _series_genre_cache.clear()
    yield
    _series_genre_cache.clear()


def _fake_client(items, status_code=200):
    """Stand-in Emby client whose /Items call answers with ``items``."""
    res = SimpleNamespace(status_code=status_code, json=lambda: {"Items": items})
    return SimpleNamespace(get=AsyncMock(return_value=res))


def _episode(series_id="SERIES-1", **extra):
    return {"Type": "Episode", "Id": "EP-1", "SeriesId": series_id, **extra}


# ── episode_genres ──────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_episode_borrows_the_genres_of_its_series():
    client = _fake_client([{"Genres": ["Drama", "Comedy"]}])
    with patch(GET_CLIENT, return_value=client):
        out = await episode_genres(_episode(), "http://emby.test", "k")
    assert out == "Drama,Comedy"


@pytest.mark.asyncio
async def test_genre_items_objects_are_accepted():
    """Some Emby versions answer GenreItems (objects) instead of Genres (names)."""
    client = _fake_client([{"GenreItems": [{"Name": "Drama"}, {"Name": ""}]}])
    with patch(GET_CLIENT, return_value=client):
        out = await episode_genres(_episode(), "http://emby.test", "k")
    assert out == "Drama"


@pytest.mark.asyncio
async def test_a_movie_never_queries_the_series_endpoint():
    with patch(GET_CLIENT) as client:
        out = await episode_genres({"Type": "Movie", "Id": "MOVIE-1"}, "http://emby.test", "k")
    assert out is None
    client.assert_not_called()


@pytest.mark.asyncio
async def test_episode_without_series_id_is_left_alone():
    with patch(GET_CLIENT) as client:
        out = await episode_genres(_episode(series_id=""), "http://emby.test", "k")
    assert out is None
    client.assert_not_called()


@pytest.mark.asyncio
async def test_a_series_is_read_from_emby_only_once():
    """Every episode of one series shares the cached answer."""
    client = _fake_client([{"Genres": ["Drama"]}])
    with patch(GET_CLIENT, return_value=client):
        first = await episode_genres(_episode(), "http://emby.test", "k")
        second = await episode_genres(_episode(), "http://emby.test", "k")
    assert (first, second) == ("Drama", "Drama")
    assert client.get.await_count == 1


@pytest.mark.asyncio
async def test_a_series_without_any_genre_is_cached_as_such():
    """Emby answering "no genre" is an answer: it must not be asked again."""
    client = _fake_client([{"Genres": []}])
    with patch(GET_CLIENT, return_value=client):
        first = await episode_genres(_episode(), "http://emby.test", "k")
        second = await episode_genres(_episode(), "http://emby.test", "k")
    assert (first, second) == (None, None)
    assert client.get.await_count == 1
    assert _series_genre_cache["SERIES-1"] == ""


@pytest.mark.asyncio
async def test_a_failed_call_is_not_cached_and_is_retried():
    res_fail = SimpleNamespace(status_code=500, json=lambda: {})
    res_ok = SimpleNamespace(status_code=200, json=lambda: {"Items": [{"Genres": ["Drama"]}]})
    client = SimpleNamespace(get=AsyncMock(side_effect=[res_fail, res_ok]))
    with patch(GET_CLIENT, return_value=client):
        first = await episode_genres(_episode(), "http://emby.test", "k")
        second = await episode_genres(_episode(), "http://emby.test", "k")
    assert (first, second) == (None, "Drama")
    assert client.get.await_count == 2


@pytest.mark.asyncio
async def test_an_unreachable_emby_never_raises():
    client = SimpleNamespace(get=AsyncMock(side_effect=RuntimeError("connection refused")))
    with patch(GET_CLIENT, return_value=client):
        out = await episode_genres(_episode(), "http://emby.test", "k")
    assert out is None
    assert "SERIES-1" not in _series_genre_cache


# ── _fetch_series_genres ────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_fetch_asks_emby_for_the_genres_of_that_series():
    client = _fake_client([{"Genres": ["Drama"]}])
    with patch(GET_CLIENT, return_value=client):
        await _fetch_series_genres("SERIES-1", "http://emby.test", "k")
    call = client.get.await_args
    assert call.args[0] == "http://emby.test/Items"
    assert call.kwargs["params"] == {"Ids": "SERIES-1", "Fields": "Genres"}


@pytest.mark.asyncio
async def test_fetch_none_on_missing_args():
    assert await _fetch_series_genres("", "http://emby.test", "k") is None
    assert await _fetch_series_genres("SERIES-1", "", "k") is None


@pytest.mark.asyncio
async def test_fetch_none_when_the_series_is_gone_from_emby():
    """An empty Items list is not "no genre": the series itself is unknown."""
    with patch(GET_CLIENT, return_value=_fake_client([])):
        assert await _fetch_series_genres("SERIES-1", "http://emby.test", "k") is None


# ── through the collector ───────────────────────────────────────────────────

def _episode_session(at, position_s=30, series_id="SERIES-1"):
    session = emby_session(at=at, position_s=position_s, item="EP-1", item_type="Episode")
    session["NowPlayingItem"]["SeriesId"] = series_id
    session["NowPlayingItem"]["SeriesName"] = "Test Series"
    return session


@pytest.mark.asyncio
async def test_a_new_episode_row_is_born_with_its_series_genres(db_session):
    with patch(GET_CLIENT, return_value=_fake_client([{"Genres": ["Drama"]}])):
        await poll(db_session, T0, _episode_session(T0))
    assert [row.genres for row in await rows(db_session)] == ["Drama"]


@pytest.mark.asyncio
async def test_a_row_born_while_emby_was_mute_heals_on_a_later_poll(db_session):
    """The series lookup failed when the row opened; the next measured poll retries."""
    res_fail = SimpleNamespace(status_code=500, json=lambda: {})
    res_ok = SimpleNamespace(status_code=200, json=lambda: {"Items": [{"Genres": ["Drama"]}]})
    client = SimpleNamespace(get=AsyncMock(side_effect=[res_fail, res_ok]))
    with patch(GET_CLIENT, return_value=client):
        await poll(db_session, T0, _episode_session(T0, position_s=30))
        assert [row.genres for row in await rows(db_session)] == [None]

        later = T0 + timedelta(seconds=10)
        await poll(db_session, later, _episode_session(later, position_s=40))
    assert [row.genres for row in await rows(db_session)] == ["Drama"]

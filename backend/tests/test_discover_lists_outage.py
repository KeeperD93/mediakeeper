"""The home rows when TMDB fails, wholly or halfway through a list."""
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from services.portal.discover_lists import (
    _fetch_list_params,
    get_oscar_winners,
    get_popular_movies,
    get_upcoming,
)
from tests._adult_marks_helpers import FILM, OTHER_FILM, ids, serve_lists

pytestmark = pytest.mark.asyncio


@pytest.fixture
def tmdb(monkeypatch):
    return serve_lists(monkeypatch)


@pytest.fixture
def clock(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr("core.ttl_cache.time", SimpleNamespace(monotonic=lambda: now[0]))
    return now


def _failure(kind: str):
    """TMDB gone, or there but answering an error: its body then holds no ``results``."""
    if kind == "unreachable":
        return ConnectionError("down")
    refused = MagicMock(status_code=503)
    refused.json = MagicMock(return_value={"status_message": "try again"})
    return [refused] * 20


@pytest.mark.parametrize("kind", ["unreachable", "answers an error"])
async def test_a_row_keeps_its_last_list_through_an_outage(db_session, tmdb, clock, kind):
    assert ids(await get_popular_movies(db_session)) == [1, 2]
    tmdb.get.side_effect = _failure(kind)

    clock[0] += 15 * 60
    assert ids(await get_popular_movies(db_session)) == [1, 2]

    tmdb.get.side_effect = None
    tmdb.get.return_value.json.return_value["results"] = [OTHER_FILM]
    clock[0] += 5 * 60
    assert ids(await get_popular_movies(db_session)) == [2]


async def test_awards_cut_after_their_first_page_are_not_kept(db_session, tmdb, clock):
    """They used to stay on that one page for six hours."""
    first_page = tmdb.get.return_value
    tmdb.get.side_effect = [first_page, ConnectionError("cut")]
    assert await get_oscar_winners(db_session) == []

    tmdb.get.side_effect = None
    clock[0] += 5 * 60
    assert sorted(ids(await get_oscar_winners(db_session))) == [1, 2]


async def test_a_row_of_films_and_series_never_shows_one_half_as_the_whole(db_session, tmdb, clock):
    def answer(url, **_kwargs):
        if url.endswith("/discover/tv") and cut:
            raise ConnectionError("cut")
        return tmdb.get.return_value

    cut = False
    tmdb.get.side_effect = answer
    whole = ids(await get_upcoming(db_session))
    cut = True
    clock[0] += 15 * 60

    assert ids(await get_upcoming(db_session)) == whole


async def test_a_row_nobody_keeps_is_empty_during_the_outage_only(db_session, tmdb):
    tmdb.get.side_effect = ConnectionError("down")
    assert await _fetch_list_params(db_session, "/discover/movie", 1, {}) == []

    tmdb.get.side_effect = None
    tmdb.get.return_value.json.return_value["results"] = [FILM]
    assert ids(await _fetch_list_params(db_session, "/discover/movie", 1, {})) == [1]

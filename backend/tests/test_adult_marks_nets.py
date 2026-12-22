"""A title confirmed as adult by hand leaves every surface the adult filter covers, at once."""
import asyncio
from unittest.mock import AsyncMock, patch

import pytest

from constants.adult_marks import MARK_PENDING, MARK_REJECTED
from services.portal import adult_marks_cache
from services.portal.adult_filter import drop_adult, is_adult_item
from services.portal.adult_marks_cache import confirmed_marks, forget_confirmed_marks
from services.portal.discover_categories import discover_paginated
from services.portal.discover_details import _details
from services.portal.discover_lists import (
    _fetch_list_params,
    get_oscar_winners,
    get_popular_movies,
)
from tests._adult_marks_helpers import add_mark, sign_in, tmdb_client

FILM = {"id": 1, "title": "Test Movie", "genre_ids": [18], "poster_path": "/a.jpg"}
OTHER_FILM = {"id": 2, "title": "Test Movie 2", "genre_ids": [18], "poster_path": "/b.jpg"}
SERIES = {"id": 1, "name": "Test Series", "genre_ids": [18], "poster_path": "/c.jpg"}


@pytest.fixture
def tmdb(monkeypatch):
    """TMDB answering two harmless films to the lists and the categories."""
    client = tmdb_client([FILM, OTHER_FILM])
    for module in ("discover_lists", "discover_categories"):
        monkeypatch.setattr(f"services.portal.{module}.get_external_client", lambda: client)
        monkeypatch.setattr(f"services.portal.{module}._get_tmdb_key", AsyncMock(return_value="k"))
        monkeypatch.setattr(f"services.portal.{module}.resolve_runtimes", AsyncMock())
    return client


def _ids(items) -> list[int]:
    return [item["tmdb_id"] for item in items]


def test_a_title_confirmed_by_hand_is_adult_whatever_the_other_nets_say():
    clean = {"tmdb_id": 1, "media_type": "movie", "title": "Test Movie", "genres": [18]}
    assert is_adult_item(clean, marked=frozenset()) is False
    assert is_adult_item(clean, marked=frozenset({(1, "movie")})) is True
    # The admin switch for genreless titles has no say in a decision made by hand.
    assert is_adult_item(clean, marked=frozenset({(1, "movie")}), hide_genreless=False) is True


def test_a_film_confirmed_by_hand_leaves_the_series_with_the_same_number_alone():
    film = {"tmdb_id": 1, "media_type": "movie", "title": "Test Movie", "genres": [18]}
    series = {"tmdb_id": 1, "media_type": "tv", "title": "Test Series", "genres": [18]}
    assert drop_adult([film, series], hide_adult=True, marked=frozenset({(1, "movie")})) == [series]
    assert drop_adult([film, series], hide_adult=True, marked=frozenset({(1, "tv")})) == [film]
    assert drop_adult([film, series], hide_adult=False, marked=frozenset({(1, "movie")})) == [film, series]


def test_the_nets_cannot_be_called_without_the_titles_confirmed_by_hand():
    """No default: a new caller that forgets them fails at once instead of showing them."""
    with pytest.raises(TypeError):
        is_adult_item({"title": "Test Movie"})
    with pytest.raises(TypeError):
        drop_adult([], hide_adult=True)


@pytest.mark.asyncio
async def test_only_confirmed_titles_are_read(db_session):
    await add_mark(db_session, 1)
    await add_mark(db_session, 1, "tv", status=MARK_PENDING)
    await add_mark(db_session, 2, status=MARK_REJECTED)

    assert await confirmed_marks() == {(1, "movie")}


@pytest.mark.asyncio
async def test_a_report_nobody_reviewed_hides_nothing(db_session, tmdb):
    await add_mark(db_session, 1, status=MARK_PENDING)

    assert _ids(await _fetch_list_params(db_session, "/discover/movie", 1, {})) == [1, 2]


@pytest.mark.asyncio
async def test_lists_drop_a_confirmed_title_for_those_who_hide_only(db_session, tmdb):
    await add_mark(db_session, 1)

    assert _ids(await _fetch_list_params(db_session, "/discover/movie", 1, {})) == [2]
    shown = await _fetch_list_params(db_session, "/discover/movie", 1, {}, include_adult=True)
    assert _ids(shown) == [1, 2]


@pytest.mark.asyncio
async def test_lists_keep_the_series_that_shares_the_number_of_a_confirmed_film(db_session, tmdb):
    await add_mark(db_session, 1)
    tmdb.get.return_value.json.return_value["results"] = [SERIES]

    assert _ids(await _fetch_list_params(db_session, "/discover/tv", 1, {})) == [1]


@pytest.mark.asyncio
async def test_categories_drop_a_confirmed_title(db_session, tmdb):
    await add_mark(db_session, 1)

    hidden = await discover_paginated(db_session, media_type="movie", include_adult=False)
    shown = await discover_paginated(db_session, media_type="movie", include_adult=True)

    assert _ids(hidden["items"]) == [2]
    assert _ids(shown["items"]) == [1, 2]


@pytest.mark.parametrize("cached_list", [get_popular_movies, get_oscar_winners])
@pytest.mark.asyncio
async def test_a_list_already_in_memory_loses_the_title_once_forgotten(db_session, tmdb, cached_list):
    """The lists are kept already filtered, up to six hours: a decision empties them."""
    assert sorted(_ids(await cached_list(db_session))) == [1, 2]

    await add_mark(db_session, 1)  # ends with ``forget_confirmed_marks``

    assert _ids(await cached_list(db_session)) == [2]


@pytest.mark.asyncio
async def test_a_list_being_built_during_the_decision_is_not_kept(db_session, tmdb):
    """It read the titles before the decision: stored, it would show the title for hours."""
    answer = tmdb.get.return_value
    asked, release = asyncio.Event(), asyncio.Event()

    async def slow(*_args, **_kwargs):
        asked.set()
        await release.wait()
        return answer

    tmdb.get.side_effect = slow
    building = asyncio.create_task(get_popular_movies(db_session))
    await asyncio.wait_for(asked.wait(), timeout=5)
    await add_mark(db_session, 1)
    release.set()
    await building

    assert _ids(await get_popular_movies(db_session)) == [2]


@pytest.mark.asyncio
async def test_a_failed_read_is_not_kept_as_an_empty_list(db_session, tmdb):
    broken = AsyncMock(side_effect=RuntimeError("database down"))
    with patch("services.portal.discover_lists.confirmed_marks", broken), pytest.raises(RuntimeError):
        await get_popular_movies(db_session)

    assert _ids(await get_popular_movies(db_session)) == [1, 2]


@pytest.mark.asyncio
async def test_the_titles_are_read_once_until_a_decision(db_session):
    with patch.object(
        adult_marks_cache, "AsyncSessionLocal", wraps=adult_marks_cache.AsyncSessionLocal,
    ) as opened:
        await confirmed_marks()
        await confirmed_marks()
        assert opened.call_count == 1
        forget_confirmed_marks()
        await confirmed_marks()
        assert opened.call_count == 2


def _detail(tmdb_id: int) -> dict:
    return {
        "id": tmdb_id, "title": "Test Movie", "overview": "A drama.",
        "genres": [{"id": 18, "name": "Drama"}],
        "recommendations": {"results": [FILM, OTHER_FILM]},
    }


@pytest.fixture
def tmdb_detail(monkeypatch):
    client = tmdb_client([])
    client.get.return_value.json.return_value = _detail(1)
    monkeypatch.setattr(_details, "get_external_client", lambda: client)
    monkeypatch.setattr(_details, "_get_tmdb_key", AsyncMock(return_value="k"))
    monkeypatch.setattr(_details, "merge_original_language_videos", AsyncMock())
    monkeypatch.setattr(_details, "resolve_runtimes", AsyncMock())


@pytest.mark.asyncio
async def test_the_page_of_a_confirmed_title_says_so(db_session, tmdb_detail):
    await add_mark(db_session, 1)

    assert (await _details.get_full_details(db_session, "movie", 1))["is_adult"] is True
    assert (await _details.get_full_details(db_session, "tv", 1))["is_adult"] is False


@pytest.mark.asyncio
async def test_the_page_tells_a_member_about_their_own_waiting_report_only(
    client, db_session, make_user, tmdb_detail,
):
    alice, bob = await make_user("alice", role="viewer"), await make_user("bob", role="viewer")
    film = await add_mark(db_session, 1, status=MARK_PENDING, reporter_user_id=alice.id)
    await add_mark(db_session, 1, "tv", status=MARK_PENDING, reporter_user_id=bob.id)

    async def reported(name: str) -> list[bool]:
        sign_in(client, name)
        pages = [await client.get(f"/api/portal/catalog/detail/{kind}/1") for kind in ("movie", "tv")]
        return [page.json()["adult_reported"] for page in pages]

    assert await reported("alice") == [True, False]
    assert await reported("bob") == [False, True]

    film.status = MARK_REJECTED
    await db_session.commit()
    assert await reported("alice") == [False, False]


@pytest.mark.asyncio
async def test_suggestions_and_search_drop_a_confirmed_title(client, db_session, make_user, tmdb_detail):
    await make_user("alice", role="viewer")
    sign_in(client, "alice")
    await add_mark(db_session, 1)
    found = [
        {"tmdb_id": 1, "media_type": "movie", "title": "Test Movie", "genres": [18]},
        {"tmdb_id": 1, "media_type": "tv", "title": "Test Series", "genres": [18]},
    ]

    page = (await client.get("/api/portal/catalog/detail/movie/9")).json()
    with patch("api.portal.catalog._detail.search_with_cache", AsyncMock(return_value=found)):
        search = (await client.get("/api/portal/catalog/search?q=test")).json()

    assert _ids(page["recommendations"]) == [2]
    assert [item["media_type"] for item in search["items"]] == ["tv"]


@pytest.mark.parametrize("path, target, payload", [
    ("person/7", "api.portal.catalog._detail.get_person_filmography", {"person": None}),
    ("collection/7", "api.portal.catalog._detail.get_collection", {"collection": None}),
    ("because-you-watched", "services.portal.personal.get_because_you_watched", {"pivot": None}),
])
@pytest.mark.asyncio
async def test_the_other_rows_drop_a_confirmed_title(client, db_session, make_user, path, target, payload):
    await make_user("alice", role="viewer")
    sign_in(client, "alice")
    await add_mark(db_session, 1)
    items = [{"tmdb_id": n, "media_type": "movie", "title": "Test Movie", "genres": [18]} for n in (1, 2)]

    with patch(target, AsyncMock(return_value={**payload, "items": items})):
        answer = (await client.get(f"/api/portal/catalog/{path}")).json()

    assert _ids(answer["items"]) == [2]

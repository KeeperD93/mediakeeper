"""The adult-content nets are actually wired to every family of surfaces.

``adult_filter`` holds the decision; these tests pin the places that call
it — the two TMDB list paths every row goes through, the media sheet, and
the request guard — so removing a call cannot pass unnoticed.
"""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


def _tmdb_page(results: list[dict]) -> AsyncMock:
    """A fake TMDB client answering one page of list results."""
    resp = MagicMock()
    resp.status_code = 200
    resp.json = MagicMock(return_value={
        "results": results, "total_pages": 1, "total_results": len(results),
    })
    fake = AsyncMock()
    fake.get = AsyncMock(return_value=resp)
    return fake


_LEAKY_RESULTS = [
    {"id": 1, "title": "Test Movie", "genre_ids": [18], "poster_path": "/a.jpg"},
    {"id": 2, "title": "Test Porn", "genre_ids": [18], "poster_path": "/b.jpg"},
    {"id": 3, "title": "Test Movie 3", "overview": "A porno shoot.",
     "genre_ids": [18], "poster_path": "/c.jpg"},
    {"id": 4, "title": "Test Movie 4", "genre_ids": [], "poster_path": "/d.jpg"},
]


@pytest.mark.asyncio
async def test_list_endpoints_drop_untagged_pornographic_titles(db_session):
    """_fetch_list_params is the single point every list and personalised
    row goes through: untagged titles must not come out of it."""
    from services.portal.discover_lists import _fetch_list_params

    with patch("services.portal.discover_lists.get_external_client",
               return_value=_tmdb_page(_LEAKY_RESULTS)), \
         patch("services.portal.discover_lists._get_tmdb_key",
               new=AsyncMock(return_value="k")), \
         patch("services.portal.discover_lists.resolve_runtimes", new=AsyncMock()):
        out = await _fetch_list_params(
            db_session, "/discover/movie", 1, {}, include_adult=False,
        )

    assert [i["tmdb_id"] for i in out] == [1]


@pytest.mark.asyncio
async def test_list_endpoints_keep_everything_when_the_viewer_allows_adult(db_session):
    from services.portal.discover_lists import _fetch_list_params

    with patch("services.portal.discover_lists.get_external_client",
               return_value=_tmdb_page(_LEAKY_RESULTS)), \
         patch("services.portal.discover_lists._get_tmdb_key",
               new=AsyncMock(return_value="k")), \
         patch("services.portal.discover_lists.resolve_runtimes", new=AsyncMock()):
        out = await _fetch_list_params(
            db_session, "/discover/movie", 1, {}, include_adult=True,
        )

    assert [i["tmdb_id"] for i in out] == [1, 2, 3, 4]


@pytest.mark.asyncio
async def test_category_browse_drops_untagged_pornographic_titles(db_session):
    """discover_paginated is the second point: categories and providers."""
    from services.portal.discover_categories import discover_paginated

    with patch("services.portal.discover_categories.get_external_client",
               return_value=_tmdb_page(_LEAKY_RESULTS)), \
         patch("services.portal.discover_categories._get_tmdb_key",
               new=AsyncMock(return_value="k")), \
         patch("services.portal.discover_categories.resolve_runtimes", new=AsyncMock()):
        result = await discover_paginated(
            db_session, media_type="movie", page=1, include_adult=False,
        )

    assert [i["tmdb_id"] for i in result["items"]] == [1]


@pytest.mark.asyncio
async def test_create_request_blocks_a_genreless_title(db_session, monkeypatch):
    """A title TMDB knows no genre for is refused too, not just hidden."""
    from services.portal import requests_create

    async def _flag(db, key):
        # Adult requests stay off; the no-genre net stays on (its default).
        return key != "portal.allow_adult_requests"

    async def _signals(media_type, tmdb_id, db=None, *, strict=False):
        return {
            "adult": False, "title": "Test Movie", "original_title": "",
            "overview": "", "genres": [], "keyword_ids": frozenset(),
        }

    monkeypatch.setattr("services.portal.admin.get_portal_flag", _flag)
    monkeypatch.setattr("services.tmdb.get_adult_signals", _signals)

    result = await requests_create.create_request(
        db_session, 1,
        {"tmdb_id": 999999, "media_type": "movie", "title": "Test Movie"},
        is_admin=False,
    )
    assert result == {"error": "adult_requests_disabled"}


@pytest.mark.asyncio
async def test_create_request_blocks_explicit_wording_without_keyword(db_session, monkeypatch):
    from services.portal import requests_create

    async def _flag(db, key):
        # Adult requests stay off; the no-genre net stays on (its default).
        return key != "portal.allow_adult_requests"

    async def _signals(media_type, tmdb_id, db=None, *, strict=False):
        return {
            "adult": False, "title": "Test Movie", "original_title": "Test Porno",
            "overview": "", "genres": [18], "keyword_ids": frozenset(),
        }

    monkeypatch.setattr("services.portal.admin.get_portal_flag", _flag)
    monkeypatch.setattr("services.tmdb.get_adult_signals", _signals)

    result = await requests_create.create_request(
        db_session, 1,
        {"tmdb_id": 999998, "media_type": "movie", "title": "Test Movie"},
        is_admin=False,
    )
    assert result == {"error": "adult_requests_disabled"}


class _DetailResponse:
    """One TMDB detail payload, served to every call of the fake client."""

    def __init__(self, payload):
        self._payload = payload
        self.status_code = 200

    def json(self):
        return self._payload


class _DetailClient:
    def __init__(self, payload):
        self._payload = payload

    async def get(self, _url, *, params=None, headers=None):
        return _DetailResponse(self._payload)


def _detail_payload(**over) -> dict:
    payload = {
        "id": 4242, "title": "Test Movie", "original_title": "Test Movie",
        "overview": "A drama.", "release_date": "2024-01-01",
        "vote_average": 7.0, "popularity": 1.0, "original_language": "fr",
        "genres": [{"id": 18, "name": "Drama"}],
        "credits": {"cast": [], "crew": []}, "videos": {"results": []},
        "recommendations": {"results": []}, "keywords": {"keywords": []},
        "reviews": {"results": []}, "production_companies": [],
        "production_countries": [], "release_dates": {"results": []},
    }
    payload.update(over)
    return payload


async def _detail_is_adult(monkeypatch, db_session, payload: dict) -> bool:
    from services.portal.discover_details import _details

    monkeypatch.setattr(_details, "get_external_client", lambda: _DetailClient(payload))
    monkeypatch.setattr(_details, "_get_tmdb_key", lambda _db: _async_key())
    monkeypatch.setattr(_details, "merge_original_language_videos", _noop)
    monkeypatch.setattr(_details, "resolve_runtimes", _noop)
    result = await _details.get_full_details(db_session, "movie", 4242)
    return result["is_adult"]


async def _async_key():
    return "test-key"


async def _noop(*_args, **_kwargs):
    return None


@pytest.mark.asyncio
async def test_detail_marks_a_genreless_title_as_adult(monkeypatch, db_session):
    """The media sheet uses the same nets, so its Request button stays in
    step with the server guard instead of failing on click."""
    assert await _detail_is_adult(monkeypatch, db_session, _detail_payload(genres=[])) is True


@pytest.mark.asyncio
async def test_detail_marks_explicit_wording_as_adult(monkeypatch, db_session):
    payload = _detail_payload(title="Test Porn", original_title="Test Porn")
    assert await _detail_is_adult(monkeypatch, db_session, payload) is True


@pytest.mark.asyncio
async def test_detail_keeps_a_normal_title_clean(monkeypatch, db_session):
    assert await _detail_is_adult(monkeypatch, db_session, _detail_payload()) is False


@pytest.mark.asyncio
async def test_list_cache_separates_viewers_who_hide_from_those_who_do_not(db_session):
    """The list cache keys on include_adult, so one viewer's results can
    never be served to a viewer with the opposite preference."""
    from services.portal.discover_lists import get_popular_movies

    get_popular_movies._cache.invalidate()
    try:
        with patch("services.portal.discover_lists.get_external_client",
                   return_value=_tmdb_page(_LEAKY_RESULTS)), \
             patch("services.portal.discover_lists._get_tmdb_key",
                   new=AsyncMock(return_value="k")), \
             patch("services.portal.discover_lists.resolve_runtimes", new=AsyncMock()):
            shown = await get_popular_movies(db_session, 1, include_adult=True)
            hidden = await get_popular_movies(db_session, 1, include_adult=False)
    finally:
        get_popular_movies._cache.invalidate()

    assert [i["tmdb_id"] for i in shown] == [1, 2, 3, 4]
    assert [i["tmdb_id"] for i in hidden] == [1]


@pytest.mark.asyncio
async def test_request_guard_asks_tmdb_once(db_session, monkeypatch):
    """The guard reads the item and its keywords in a single upstream call,
    so the added nets cost nothing per request."""
    from services import tmdb

    calls: list[dict] = []

    class _CountingClient:
        async def get(self, url, *, params=None, headers=None):
            calls.append({"url": url, "params": params})
            resp = MagicMock()
            resp.status_code = 200
            resp.json = MagicMock(return_value={
                "id": 1, "title": "Test Movie", "original_title": "Test Movie",
                "overview": "A drama.", "adult": False,
                "genres": [{"id": 18, "name": "Drama"}],
                "keywords": {"keywords": [{"id": 198385}]},
            })
            return resp

    monkeypatch.setattr(tmdb, "_get_tmdb_key", AsyncMock(return_value="k"))
    monkeypatch.setattr(tmdb, "get_external_client", lambda: _CountingClient())

    signals = await tmdb.get_adult_signals("movie", 1, db_session, strict=True)

    assert len(calls) == 1
    assert calls[0]["params"] == {"append_to_response": "keywords"}
    assert signals["keyword_ids"] == {198385}
    assert signals["genres"] == [18]

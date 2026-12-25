"""A title to follow is looked up in the language of whoever looks for it."""
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from services import watchlist_tracking
from tests._subtitle_fakes import _FakeResponse


@pytest.mark.asyncio
@pytest.mark.parametrize("reader, language", [("fr", "fr-FR"), ("en", "en-US")])
async def test_the_search_speaks_the_language_of_the_reader(authed_client, monkeypatch, reader, language):
    asked = []

    async def get(url, params, **_):
        asked.append((url.rsplit("/3/", 1)[1], params["language"]))
        found = {"id": 12345, "media_type": "tv", "name": "Test Show"}
        return _FakeResponse(200, {"results": [found], "number_of_seasons": 2})

    monkeypatch.setattr(watchlist_tracking, "_get_tmdb_key", AsyncMock(return_value="k"))
    monkeypatch.setattr(watchlist_tracking, "get_external_client", lambda: SimpleNamespace(get=get))
    answer = await authed_client.get("/api/watchlist/search", params={"q": "test"}, headers={"X-MK-Locale": reader})
    assert answer.json()[0]["total_seasons"] == 2
    assert asked == [("search/multi", language), ("tv/12345", language)]

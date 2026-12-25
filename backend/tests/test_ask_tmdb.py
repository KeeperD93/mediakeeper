"""What TMDB is really asked, down to the address."""
import httpx

from services.watchlist_scanner import _tmdb, ask_tmdb


async def test_what_is_looked_for_goes_along_with_the_language(db_session, monkeypatch):
    """The parameters of a question replace what its address says after the « ? »: a name written there would be lost."""
    asked = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append((request.url.path, dict(request.url.params)))
        return httpx.Response(200, json={"results": []})

    monkeypatch.setattr("services.tmdb._cached_key", "key")
    async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as client:
        monkeypatch.setattr(_tmdb, "get_external_client", lambda: client)
        assert await ask_tmdb(db_session, "/search/tv", "de-DE", strict=True, query="Test & Söhne?") == {"results": []}
    assert asked == [("/3/search/tv", {"language": "de-DE", "query": "Test & Söhne?"})]

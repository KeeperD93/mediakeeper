"""What TMDB is really asked, down to the address."""
from types import SimpleNamespace

import httpx
import pytest

from services.watchlist_scanner import TmdbSilent, _tmdb, ask_tmdb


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


@pytest.mark.parametrize(("patient", "refusals", "asked", "waited"), [(True, 1, 2, [7]), (True, 2, 2, [7]), (False, 1, 1, [])])
async def test_a_question_too_many_is_asked_again_by_who_can_wait(db_session, monkeypatch, patient, refusals, asked, waited):
    """Once, after the wait TMDB wants: thousands follow each other in the loop. A page has its answer at once, or none."""
    answers = iter([httpx.Response(429, headers={"Retry-After": "7"})] * refusals + [httpx.Response(200, json={"id": 7})])
    questions, waits = [], []

    def answer(request: httpx.Request) -> httpx.Response:
        questions.append(request.url.path)
        return next(answers)

    async def sleep(seconds):
        waits.append(seconds)

    monkeypatch.setattr("services.tmdb._cached_key", "key")
    monkeypatch.setattr(_tmdb, "asyncio", SimpleNamespace(sleep=sleep), raising=False)
    async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as client:
        monkeypatch.setattr(_tmdb, "get_external_client", lambda: client)
        if len(waited) == refusals:
            assert await ask_tmdb(db_session, "/tv/7", strict=True, patient=patient) == {"id": 7}
        else:
            with pytest.raises(TmdbSilent):
                await ask_tmdb(db_session, "/tv/7", strict=True, patient=patient)
    assert (len(questions), waits) == (asked, waited)

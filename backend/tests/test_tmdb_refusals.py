"""TMDB refuses to answer, or has no such title: two things a screen must not mix up."""
import pytest

from services import tmdb

QUESTIONS = [
    lambda: tmdb.search_movie("Test Movie"), lambda: tmdb.search_tv("Test Show"),
    lambda: tmdb.get_tv_seasons(1), lambda: tmdb.get_season_episodes(1, 1),
]


@pytest.fixture
def answers(monkeypatch):
    """Every question is answered with this status, and a body that says why."""
    def with_status(status_code: int) -> None:
        class Answer:
            def json(self):
                return {"status_message": "refused"}

        Answer.status_code = status_code

        class Client:
            async def get(self, *_, **__):
                return Answer()

        monkeypatch.setattr(tmdb, "_cached_key", "test-key")
        monkeypatch.setattr(tmdb, "get_external_client", Client)

    return with_status


@pytest.mark.parametrize("ask", QUESTIONS)
@pytest.mark.parametrize("status_code", [401, 429, 503])
@pytest.mark.asyncio
async def test_a_refusal_is_told_as_one(answers, ask, status_code):
    answers(status_code)
    assert "error" in await ask()


@pytest.mark.parametrize("ask", QUESTIONS)
@pytest.mark.asyncio
async def test_a_title_or_a_season_tmdb_does_not_have_is_empty(answers, ask):
    answers(404)
    assert await ask() == []

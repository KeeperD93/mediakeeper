"""How many subtitles OpenSubtitles has for a title, next to it in the Library tab."""
from types import SimpleNamespace

import pytest
from sqlalchemy import update

from models.settings import Setting
from services.opensubtitles import matrix
from services.subtitle_profiles import create_profile, set_default_profile
from tests._answering_services import (  # noqa: F401 -- fixture
    each_failure,
    services,
)

SEARCH = "/api/v1/subtitles"


@pytest.fixture(autouse=True)
def _nothing_known_yet(monkeypatch):
    monkeypatch.setattr(matrix, "_os_count_cache", {})


async def _counts(client, *numbers: str) -> dict:
    """By IMDb number, or by TMDB number for those that are digits alone."""
    items = [{"imdb_id" if number.startswith("tt") else "tmdb_id": number, "type": "Movie"} for number in numbers]
    answer = await client.post("/api/subtitles/available-count", json={"items": items})
    assert answer.status_code == 200
    return answer.json()


async def test_each_title_is_counted_once_an_hour(services, authed_client, monkeypatch):
    """By its IMDb number without its letters, or by that of TMDB."""
    now = 1_800_000_000.0
    monkeypatch.setattr(matrix, "_time", SimpleNamespace(time=lambda: now))  # of this module alone: sessions end too
    held = {("100", None): 7, (None, "12"): 3}
    services.gives[SEARCH] = lambda request: {
        "total_count": held[request.url.params.get("imdb_id"), request.url.params.get("tmdb_id")],
    }
    assert await _counts(authed_client, "tt100", "12") == {"tt100": 7, "12": 3}

    held[None, "12"] = 4
    now += 3599
    assert await _counts(authed_client, "12") == {"12": 3}
    now += 1
    assert await _counts(authed_client, "12") == {"12": 4}


@pytest.mark.parametrize(("profile", "asked_for"), [(["spa", "ger"], "es,de"), (None, "fr,en")])
async def test_the_languages_counted_are_those_of_the_default_profile(
    services, authed_client, db_session, profile, asked_for,
):
    if profile:
        created = await create_profile(db_session, {"name": "Test profile", "languages": profile})
        await set_default_profile(db_session, created["id"])
    services.gives[SEARCH] = {"total_count": 1}
    await _counts(authed_client, "tt100")
    assert services.asked[-1].params["languages"] == asked_for


@each_failure
async def test_a_title_that_could_not_be_counted_is_asked_for_again(services, authed_client, failure):
    """And the others beside it have their own."""
    services.gives[SEARCH] = lambda request: failure if request.url.params["imdb_id"] == "100" else {"total_count": 5}
    counts = await _counts(authed_client, "tt100", "tt200")
    assert (counts.get("tt100") or 0, counts["tt200"]) == (0, 5)

    services.gives[SEARCH] = {"total_count": 9}
    assert await _counts(authed_client, "tt100", "tt200") == {"tt100": 9, "tt200": 5}


async def test_nothing_is_counted_without_a_key_or_a_number(services, authed_client, db_session):
    assert await _counts(authed_client) == {}
    answer = await authed_client.post("/api/subtitles/available-count", json={"items": [{"type": "Movie"}]})
    assert answer.json() == {}
    await db_session.execute(update(Setting).where(Setting.key == "opensubtitles.api_key").values(value=""))
    await db_session.commit()
    assert await _counts(authed_client, "tt100") == {}
    assert services.asked == []

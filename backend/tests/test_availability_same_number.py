"""TMDB numbers movies and series apart: a movie and a series can bear the same number, and are never one another."""
import pytest

from api.portal import availability
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from services.portal.profiles import get_or_create_profile

NUMBER = 12345


@pytest.fixture
async def viewer(client, admin_user, db_session, portal_login):
    await portal_login(client)
    await get_or_create_profile(db_session, admin_user)
    return client


@pytest.fixture
def asked(monkeypatch) -> list[str]:
    """The ids Emby is asked the episodes of. The series has two aired episodes, Emby holds the first."""
    ids: list[str] = []

    async def of_series(*_):
        return {"status": "Ended", "seasons": [{"season_number": 1}]}

    async def of_season(*_):
        return {"episodes": [{"episode_number": number, "air_date": "2020-01-01"} for number in (1, 2)]}

    async def no_config(_):
        return None

    async def held(_, emby_id):
        ids.append(emby_id)
        return {(1, 1): []}

    monkeypatch.setattr(availability, "_tmdb_series", of_series)
    monkeypatch.setattr(availability, "_tmdb_season", of_season)
    monkeypatch.setattr(availability, "_get_emby_episodes", held)
    monkeypatch.setattr(availability, "_get_emby_config", no_config)
    return ids


async def _hold(db, **titles: str) -> None:
    """``movie="film-1"``: this kind of title, under this id of Emby."""
    db.add_all(
        EmbyTmdbIndex(emby_item_id=emby_id, tmdb_id=NUMBER, media_type=kind, title=f"Test {kind}")
        for kind, emby_id in titles.items()
    )
    await db.commit()


async def _available(viewer) -> dict[str, tuple[str, str] | None]:
    answer = await viewer.post("/api/portal/availability", json={
        "items": [{"tmdb_id": NUMBER, "media_type": "tv"}, {"tmdb_id": NUMBER, "media_type": "movie"}],
    })
    assert answer.status_code == 200, answer.text
    return {
        title: held and (held["availability"], held["emby_item_id"]) for title, held in answer.json()["results"].items()
    }


async def test_a_series_nobody_has_is_not_the_movie_of_its_number(viewer, db_session, asked):
    await _hold(db_session, movie="film-1")

    assert await _available(viewer) == {"tv:12345": None, "movie:12345": ("full", "film-1")}
    assert asked == []


async def test_a_movie_nobody_has_is_not_the_series_of_its_number(viewer, db_session, asked):
    await _hold(db_session, tv="show-1")

    assert await _available(viewer) == {"tv:12345": ("partial", "show-1"), "movie:12345": None}
    assert asked == ["show-1"]


async def test_a_movie_and_a_series_of_one_number_each_have_their_own(viewer, db_session, asked):
    await _hold(db_session, movie="film-1", tv="show-1")

    assert await _available(viewer) == {"tv:12345": ("partial", "show-1"), "movie:12345": ("full", "film-1")}
    assert asked == ["show-1"]


async def test_the_episodes_of_a_series_nobody_has_are_not_asked_of_a_movie(viewer, db_session, monkeypatch):
    async def source(_):
        return {"url": "http://emby.invalid", "api_key": "test"}

    def nobody():
        raise AssertionError("Emby was asked")

    monkeypatch.setattr(availability, "get_active_media_source", source)
    monkeypatch.setattr(availability, "get_internal_client", nobody)
    await _hold(db_session, movie="film-1")

    answer = await viewer.get(f"/api/portal/availability/tv/{NUMBER}/episodes")

    assert answer.json() == {"in_emby": False, "seasons": {}}

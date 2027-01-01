"""The pages of the portal wait for Emby and TMDB without a database connection: a few members on the
home, and the bell of another one would not answer before they do."""
import pytest
from sqlalchemy import update

from api.portal import auth
from core.database import AsyncSessionLocal
from models.playback_stats import PlaybackSession
from models.portal.profile import UserProfile
from tests._slow_services import alice, forget, services, site  # noqa: F401 -- fixtures

PAGES = [
    "library/recent", "library/recommended", "library/continue", "library/genre/i1", "library/surprise?kind=movie",
    "library/localized-meta?tmdb_id=11&media_type=movie", "top20", "daily-digest",
    "availability/tv/12/episodes", "tickets/emby/search?q=test", "tickets/emby/series/s1/seasons",
    "trailers/random", "trailers/resolve?media_type=movie&tmdb_id=11", "trailers/resolve?media_type=movie&tmdb_id=11&emby_item_id=i1",
    "catalog/profile-full", "catalog/watch-history", "catalog/category/watch-history", "catalog/category/recently-added",
    "catalog/tv/12/seasons", "catalog/tv/12/season/1", "catalog/watch-providers",
]
CARDS = {"items": [{"tmdb_id": 11, "media_type": "movie"}, {"tmdb_id": 12, "media_type": "tv"}, {"tmdb_id": 14, "media_type": "tv"}]}


@pytest.mark.parametrize("answer", [200, 500, None], ids=["they answer", "they refuse", "they say nothing"])
async def test_a_page_waits_without_a_connection(services, alice, forget, answer):
    services.status = answer
    for page in PAGES:
        forget()
        for _ in ("cold", "warm"):
            assert (await services.open_at_once(alice, f"/api/portal/{page}")).status_code == 200, page

    assert services.asked == {f"/api/portal/{page}" for page in PAGES}
    assert services.held == set()


@pytest.mark.parametrize("answer, there, nobody", [(200, 200, 200), (500, 404, 204), (None, 404, 204)])
async def test_a_picture_is_waited_for_without_a_connection(services, alice, forget, answer, there, nobody):
    services.status = answer

    assert (await services.open_at_once(alice, "/api/emby/image/i1")).status_code == there
    assert (await services.open_at_once(alice, "/api/emby/user-image/u1")).status_code == nobody
    assert len(services.asked) == 2
    assert services.held == set()


async def test_the_first_visit_of_a_day_gives_its_connection_back_before_what_follows(site, alice, forget, monkeypatch):
    """The check that follows takes one: at the same instant, fifteen visits would hold them all and wait."""
    held = []

    async def check(*_, **__) -> None:
        held.append(site.pool.checkedout())

    monkeypatch.setattr(auth, "safe_check_all_achievements_in_new_session", check)
    assert (await alice.get("/api/portal/auth/me")).status_code == 200
    assert held == [0]


async def test_a_trailer_of_emby_is_checked_without_a_connection(services, alice, forget):
    page = "/api/portal/trailers/emby/i1"

    assert (await services.open_at_once(alice, page)).status_code == 404  # a film, not a trailer
    assert (services.asked, services.held) == ({page}, set())


async def test_the_cards_of_the_home_are_checked_without_a_connection(services, alice, forget):
    """Each series opens a session of its own, up to eight at once for one member."""
    answer = await services.open_at_once(alice, "/api/portal/availability", json=CARDS)

    # What was read of the library before waiting is still there after.
    assert {number: card["emby_item_id"] for number, card in answer.json()["results"].items()} == {
        "movie:11": "i1", "tv:12": "s1", "tv:14": "s2",
    }
    assert services.asked
    assert services.held == set()


async def test_what_was_read_before_waiting_is_still_shown(services, alice, forget):
    digest = (await services.open_at_once(alice, "/api/portal/daily-digest")).json()["digest"]
    profile = (await services.open_at_once(alice, "/api/portal/catalog/profile-full")).json()

    assert [title["emby_item_id"] for title in digest["recent_adds"]] == ["i1", "i2", "s1", "s2"]
    assert (digest["me"]["display_name"], digest["level"]["level"]) == ("Alice", 1)
    assert profile["stats"]["total_plays"] == 5
    assert len(profile["recent_watches"]) == 4
    assert [series["remaining_count"] for series in profile["next_to_finish"]] == [1, 1]


async def test_a_member_known_by_name_alone_waits_without_a_connection_either(services, alice, forget):
    """Emby cannot say what they finished: their plays do, read again between two of its answers."""
    async with AsyncSessionLocal() as db:
        await db.execute(update(UserProfile).values(emby_user_id=None))
        await db.execute(update(PlaybackSession).values(user_id=""))
        await db.commit()

    profile = (await services.open_at_once(alice, "/api/portal/catalog/profile-full")).json()

    assert len(profile["recent_watches"]) == 4
    assert services.held == set()


async def test_the_cinema_room_gives_all_its_trailers_in_every_language(services, alice, forget):
    """They are looked for at the same time, once the titles are named in the language of the member:
    the session has no connection left then, and two readings at once would fail to open one."""
    answer = await services.open_at_once(alice, "/api/portal/trailers/random")

    assert [trailer["emby_item_id"] for trailer in answer.json()["items"]] == ["i1", "i2", "s1", "s2"]

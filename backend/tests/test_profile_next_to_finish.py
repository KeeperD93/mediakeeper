"""Mon profil: the series begun and not finished, and the requests of the member."""
from datetime import timedelta

import pytest
from sqlalchemy import select, update

from models.portal.request import MediaRequest
from models.settings import Setting
from models.user import User
from tests._answering_services import (  # noqa: F401 -- fixture
    each_failure,
    services,
)
from tests._profile_media_server import (  # noqa: F401 -- fixture
    HER_ITEMS,
    NOON,
    UNNAMED,
    alice,
    episode,
    film,
    holds,
    open_page,
    play,
    remember,
    series,
)

REQUESTS = "/api/portal/catalog/my-requests"


def _begun(show: int, watched: int, held: int) -> list[dict]:
    return [episode(show, number, times=number <= watched) for number in range(1, held + 1)]


async def _to_finish(visitor) -> list[tuple[str, int, int, int]]:
    """Their title, then the episodes there are, those watched and those left."""
    return [
        (one["title"], one["total_count"], one["watched_count"], one["remaining_count"])
        for one in (await open_page(visitor))["next_to_finish"]
    ]


async def test_the_closest_to_its_end_comes_first(services, alice, db_session):
    """With as many left, the one watched the most. Neither a series finished nor one only tried."""
    stories = [
        *_begun(1, 1, 6), *_begun(2, 8, 10), *_begun(3, 3, 5), *_begun(4, 4, 4), *_begun(5, 0, 3),
        # Neither its special nor the episode nobody has a file of is left to watch.
        *_begun(6, 2, 3), episode(6, 1, season=0), episode(6, 4, LocationType="Virtual"),
    ]
    holds(services, *(series(number) for number in range(1, 7)), episodes=stories)
    await remember(db_session, *(play(episode(number, 1), ago=9 - number) for number in range(1, 7)))
    assert await _to_finish(alice) == [
        ("Test Show 6", 3, 2, 1), ("Test Show 2", 10, 8, 2), ("Test Show 3", 5, 3, 2), ("Test Show 1", 6, 1, 5),
    ]


async def test_a_card_opens_its_page_and_the_media_server(services, alice, db_session):
    holds(services, series(7), episodes=_begun(7, 1, 2))
    await remember(db_session, play(episode(7, 1), ago=3), play(episode(7, 1), ago=1))
    [card] = (await open_page(alice))["next_to_finish"]
    assert (card["tmdb_id"], card["media_type"], card["poster_url"]) == (7, "tv", "/api/emby/image/s7?type=Primary")
    assert card["emby_url"] == "http://emby.test/web/index.html#!/item?id=s7&serverId=server"
    assert card["watched_at"].startswith((NOON - timedelta(hours=1)).isoformat()[:19])


async def test_no_more_than_ten_are_shown(services, alice, db_session):
    shows = range(10, 22)
    holds(services, *map(series, shows), episodes=[story for show in shows for story in _begun(show, 1, show)])
    await remember(db_session, *(play(episode(show, 1), ago=show) for show in shows))
    assert [title for title, *_ in await _to_finish(alice)] == [f"Test Show {show}" for show in range(10, 20)]


async def test_without_an_account_known_there_the_plays_tell(services, alice, db_session):
    stories = _begun(1, 0, 3)
    holds(services, series(1), episodes=stories)
    await remember(
        db_session, play(stories[0], user_id=UNNAMED),
        play(stories[1], ago=1, watched=0.5, user_id=UNNAMED), play(stories[1], ago=2, watched=0.6, user_id=UNNAMED),
        play(stories[2], ago=3, watched=0.5, user_id=UNNAMED),
    )
    assert await _to_finish(alice) == [("Test Show 1", 3, 2, 1)]


@each_failure
async def test_a_series_that_does_not_come_leaves_the_others(services, alice, db_session, failure):
    holds(services, series(1), series(2), episodes=[*_begun(1, 1, 2), *_begun(2, 1, 2)])
    services.gives["/Shows/s1/Episodes"] = failure
    await remember(db_session, play(episode(1, 1)), play(episode(2, 1), ago=1))
    assert await _to_finish(alice) == [("Test Show 2", 2, 1, 1)]


@each_failure
async def test_a_media_server_that_fails_leaves_the_page_standing(services, alice, db_session, failure):
    services.gives |= dict.fromkeys(("/Items", HER_ITEMS, "/Shows/s1/Episodes", "/System/Info"), failure)
    await remember(db_session, play(episode(1, 1)))
    assert await _to_finish(alice) == []


async def test_without_a_media_server_nobody_is_asked(services, alice, db_session):
    await db_session.execute(update(Setting).where(Setting.key == "emby.enabled").values(value="false"))
    await remember(db_session, play(episode(1, 1)), play(film(1), ago=1))
    page = await open_page(alice)
    assert (page["next_to_finish"], page["recent_watches"], page["stats"]["total_plays"]) == ([], [], 2)
    assert not [url for url in services.asked if url.host == "emby.test"]


async def test_the_requests_of_a_member_come_page_after_page(services, alice, db_session):
    """The last ones first, and nobody else's. The profile shows twenty."""
    bob = User(username="bob", hashed_password="unused", is_active=True, must_change_password=False)
    db_session.add(bob)
    await db_session.flush()
    member = await db_session.scalar(select(User.id).where(User.username == "alice"))
    db_session.add_all(
        MediaRequest(
            user_id=bob.id if number == 81 else member, tmdb_id=number, media_type="movie", title=f"Test Movie {number}",
            year=2026, created_at=NOON - timedelta(hours=number), status="rejected" if number == 1 else "pending",
            reject_reason="Too long" if number == 1 else None, retry_count=int(number == 1),
        ) for number in range(1, 82)
    )
    await db_session.commit()

    pages = [await open_page(alice, REQUESTS, page=number) for number in (1, 2, 3)]
    assert [[one["tmdb_id"] for one in page["items"]] for page in pages] == [[*range(1, 41)], [*range(41, 81)], []]
    assert [page["has_more"] for page in pages] == [True, False, False]  # the second one is full
    first, second = pages[0]["items"][:2]
    assert (first["title"], first["year"], first["_request_status"], first["_reject_reason"], first["_retry_count"]) == (
        "Test Movie 1", 2026, "rejected", "Too long", 1,
    )
    assert (second["_request_status"], second["_reject_reason"], second["_retry_count"]) == ("pending", None, 0)

    shown = (await open_page(alice))["my_requests"]
    assert [one["tmdb_id"] for one in shown] == [*range(1, 21)]
    assert (shown[0]["status"], shown[0]["reject_reason"], shown[0]["retry_count"]) == ("rejected", "Too long", 1)


@pytest.mark.parametrize("asked", [{"page": 0}, {"page": 501}])
async def test_a_page_nobody_can_turn_to_is_refused(services, alice, asked):
    for address in (REQUESTS, "/api/portal/catalog/watch-history"):
        assert (await alice.get(address, params=asked)).status_code == 422


async def test_a_series_without_a_number_leaves_its_place(services, alice, db_session):
    """A click would open the page of another title, or none."""
    shows = [series(1, ProviderIds={}), *(series(number) for number in range(2, 12))]
    holds(services, *shows, episodes=[one for number in range(1, 12) for one in _begun(number, 1, 2)])
    await remember(db_session, *(play(episode(number, 1), ago=number) for number in range(1, 12)))
    shown = (await open_page(alice))["next_to_finish"]
    assert {one["tmdb_id"] for one in shown} == set(range(2, 12))


async def test_a_series_is_not_lost_behind_a_longer_name(services, alice, db_session):
    """The media server gives first the finished one, whose name holds that of the other."""
    stories = [*_begun(1, 1, 2), *_begun(5, 2, 2)]
    holds(services, series(5, Name="Test Show 1 Again"), series(1), episodes=stories)
    await remember(db_session, play(stories[0]))
    assert [one["tmdb_id"] for one in (await open_page(alice))["next_to_finish"]] == [1]

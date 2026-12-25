"""Mon profil: the film and the series seen the most, and how many times."""
import pytest

from tests._answering_services import (  # noqa: F401 -- fixture
    each_failure,
    services,
)
from tests._profile_media_server import (  # noqa: F401 -- fixture
    HER_ITEMS,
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


async def _most_seen(visitor) -> tuple[dict | None, dict | None]:
    stats = (await open_page(visitor))["stats"]
    return stats["most_rewatched_movie"], stats["most_rewatched_series"]


async def test_the_film_seen_the_most_is_the_one_the_media_server_counts(services, alice, db_session):
    """Marked as seen there, or played elsewhere: more than the plays kept here tell."""
    films = [film(1, times=2), film(2, times=5), film(3, times=4)]
    holds(services, *films)
    await remember(db_session, *(play(one, ago=ago) for one in films for ago in range(2)))
    found, show = await _most_seen(alice)
    assert (found, show) == ({"title": "Test Movie 2", "count": 5, "poster_url": "/api/emby/image/f2?type=Primary"}, None)
    assert (await open_page(alice))["stats"]["most_rewatched"] == found


async def test_seen_once_is_not_seen_again(services, alice, db_session):
    story = episode(1, 1, times=1)
    holds(services, film(1, times=1), series(1), episodes=[story])
    await remember(db_session, play(film(1)), play(story))
    assert await _most_seen(alice) == (None, None)


async def test_a_series_is_seen_again_once_all_of_it_is(services, alice, db_session):
    """Its specials aside, and the episodes the media server has no file of."""
    stories = [
        episode(1, 1, times=3), episode(1, 2, times=2), episode(1, 1, season=2, times=4),
        episode(1, 1, season=0), episode(1, 9, season=None), episode(1, 3, LocationType="Virtual"),
        # One episode seen ten times is not the series.
        episode(2, 1, times=10), episode(2, 2, times=1),
        episode(3, 1, season=0, times=6),
    ]
    holds(services, series(1), series(2), series(3), episodes=stories)
    await remember(db_session, *(play(stories[n]) for n in (0, 6, 8)))
    _, show = await _most_seen(alice)
    assert show == {"title": "Test Show 1", "count": 2, "poster_url": "/api/emby/image/s1?type=Primary"}


async def test_without_an_account_known_there_the_plays_tell(services, alice, db_session):
    """Seen to the end, or in several times that make a whole one. A play longer than the film counts for one."""
    films, stories = [film(number) for number in (1, 2, 3)], [episode(1, 1), episode(1, 2)]
    holds(services, *films, series(1), episodes=stories)
    await remember(
        db_session,
        *(play(films[0], ago=ago, user_id=UNNAMED) for ago in range(2)),
        play(films[0], ago=5, watched=0.6, user_id=UNNAMED), play(films[0], ago=6, watched=0.5, user_id=UNNAMED),
        play(films[1], ago=7, user_id=UNNAMED), play(films[1], ago=8, watched=0.5, user_id=UNNAMED),
        # Imported: how long it was played, and not of how long a film.
        play(films[2], ago=9, watched=50, duration_ticks=0, user_id=UNNAMED),
        *(play(story, ago=10 + ago, user_id=UNNAMED) for story in stories for ago in range(2)),
    )
    found, show = await _most_seen(alice)
    assert (found["title"], found["count"]) == ("Test Movie 1", 3)
    assert (show["title"], show["count"]) == ("Test Show 1", 2)


@each_failure
async def test_a_media_server_that_fails_empties_these_two_alone(services, alice, db_session, failure):
    await remember(db_session, *(play(film(1), ago=ago) for ago in range(3)), play(episode(1, 1), ago=4))
    services.gives |= dict.fromkeys(("/Items", HER_ITEMS, "/Shows/s1/Episodes", "/System/Info"), failure)
    assert await _most_seen(alice) == (None, None)
    assert (await open_page(alice))["stats"]["total_plays"] == 4


@each_failure
async def test_a_series_that_does_not_come_leaves_the_others(services, alice, db_session, failure):
    stories = [episode(1, 1, times=9), episode(2, 1, times=2)]
    holds(services, series(1), series(2), episodes=stories)
    services.gives["/Shows/s1/Episodes"] = failure
    await remember(db_session, *map(play, stories))
    _, show = await _most_seen(alice)
    assert (show["title"], show["count"]) == ("Test Show 2", 2)


async def test_somebody_who_watched_nothing(services, alice):
    stats = (await open_page(alice))["stats"]
    assert (stats["most_rewatched"], stats["most_rewatched_movie"], stats["most_rewatched_series"]) == (None, None, None)
    assert (stats["total_plays"], stats["total_minutes"]) == (0, 0)


@pytest.mark.parametrize(("film_seen", "series_seen", "wins"), [(2, 5, "Test Show 1"), (5, 2, "Test Movie 1"), (3, 3, "Test Movie 1")])
async def test_the_one_seen_the_most_wins_whatever_it_is(services, alice, db_session, film_seen, series_seen, wins):
    movie, story = film(1, times=film_seen), episode(1, 1, times=series_seen)
    holds(services, movie, series(1), episodes=[story])
    await remember(db_session, play(movie), play(story, ago=1))
    assert (await open_page(alice))["stats"]["most_rewatched"]["title"] == wins

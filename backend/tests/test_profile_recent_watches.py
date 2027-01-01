"""Mon profil: what was watched last, and the page of everything watched."""
import pytest

from models.settings import Setting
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

HISTORY = "/api/portal/catalog/watch-history"
NO_NUMBER, NO_PICTURE = {"ProviderIds": {}}, {"ImageTags": {}}


async def _shown(visitor, page: str) -> list[tuple[str, str]]:
    """The titles in their order, and whether each was watched to its end."""
    shown = (await open_page(visitor))["recent_watches"] if page == "profile" else (await open_page(visitor, page))["items"]
    return [(one["title"], one["watch_status"]) for one in shown]


both_pages = pytest.mark.parametrize("page", ["profile", HISTORY], ids=["profile", "history"])


@both_pages
async def test_the_last_ones_come_first_each_once(services, alice, db_session, page):
    """A series is one title, whatever was watched of it. It is watched once all of it is, a film once the media
    server says so: it can have been seen elsewhere."""
    stories = [episode(1, 1, times=1), episode(1, 2, times=1), episode(1, 1, season=0), episode(2, 1, times=1), episode(2, 2)]
    films = [film(1, times=1), film(2), film(3, times=1)]
    holds(services, *films, series(1), series(2), episodes=stories)
    await remember(
        db_session, play(films[1], ago=1, watched=0.4), play(stories[1], ago=2), play(films[0], ago=3), play(stories[0], ago=4),
        play(films[1], ago=5, watched=0.2), play(stories[3], ago=6), play(films[2], ago=7, watched=0.4),
    )
    assert await _shown(alice, page) == [
        ("Test Movie 2", "in_progress"), ("Test Show 1", "watched"), ("Test Movie 1", "watched"), ("Test Show 2", "in_progress"),
        ("Test Movie 3", "watched"),
    ]


@both_pages
async def test_what_has_no_page_of_its_own_is_left_out(services, alice, db_session, page):
    """A click opens the page of the title, by its TMDB number, and its picture is the button."""
    kept, lost = film(1, times=1), episode(9, 1)
    left_out = [film(2, **NO_NUMBER), film(3, **NO_PICTURE), film(4, ProviderIds={"Tmdb": "none"}), film(5, Type="Audio")]
    holds(services, kept, *left_out)
    await remember(
        db_session, play(kept), play(lost, ago=1), play(episode(1, 1), ago=2, series_name=None),
        *(play(one, ago=3 + ago) for ago, one in enumerate(left_out)), play(film(6), ago=9),
    )
    assert await _shown(alice, page) == [("Test Movie 1", "watched")]


async def test_a_title_barely_started_is_not_among_the_last_ones(services, alice, db_session):
    """Its best play counts."""
    films = [film(number) for number in (1, 2, 3)]
    stories = [episode(1, 1), episode(2, 1)]
    holds(services, *films, series(1), series(2), episodes=stories)
    await remember(
        db_session, play(films[0], watched=0.09), play(films[1], ago=1, watched=0.05), play(films[1], ago=2, watched=0.5),
        play(films[2], ago=3, watched=0.1),
        play(stories[0], ago=5, watched=0.05), play(stories[1], ago=6, watched=0.02), play(stories[1], ago=7, watched=0.3),
    )
    assert [title for title, _ in await _shown(alice, "profile")] == ["Test Movie 2", "Test Movie 3", "Test Show 2"]


async def test_what_the_plays_tell_when_nobody_says_what_was_watched(services, alice, db_session):
    films = [film(number) for number in (1, 2)]
    stories = [episode(1, 1), episode(1, 2), episode(2, 1), episode(2, 2)]
    holds(services, *films, series(1), series(2), episodes=stories)
    await remember(
        db_session, play(films[0], watched=0.85, user_id=UNNAMED), play(films[1], ago=1, watched=0.84, user_id=UNNAMED),
        *(play(story, ago=2 + ago, user_id=UNNAMED) for ago, story in enumerate(stories[:3])),
    )
    assert await _shown(alice, "profile") == [
        ("Test Movie 1", "watched"), ("Test Movie 2", "in_progress"), ("Test Show 1", "watched"), ("Test Show 2", "in_progress"),
    ]


@pytest.mark.parametrize(("public", "opens"), [("", "http://emby.test"), ("https://watch.test/", "https://watch.test")])
async def test_a_card_opens_its_page_and_the_media_server(services, alice, db_session, public, opens):
    db_session.add(Setting(key="emby.public_url", value=public))
    holds(services, film(1, times=1), series(2), episodes=[episode(2, 1)])
    await remember(db_session, play(film(1)), play(episode(2, 1), ago=1))
    movie, show = (await open_page(alice))["recent_watches"]

    assert movie == {
        "title": "Test Movie 1", "emby_item_id": "f1", "tmdb_id": 1, "media_type": "movie", "watch_status": "watched",
        "poster_url": "/api/emby/image/f1?type=Primary", "availability": "full", "watched_at": movie["watched_at"],
        "emby_url": f"{opens}/web/index.html#!/item?id=f1&serverId=server",
    }
    assert movie["watched_at"].startswith(NOON.isoformat()[:19])
    assert (show["tmdb_id"], show["media_type"], show["emby_item_id"]) == (2, "tv", "s2")


async def test_the_profile_shows_twenty_of_them(services, alice, db_session):
    films = [film(number, times=1) for number in range(1, 26)]
    holds(services, *films)
    await remember(db_session, *(play(one, ago=number) for number, one in enumerate(films)))
    assert [title for title, _ in await _shown(alice, "profile")] == [one["Name"] for one in films[:20]]


async def test_everything_watched_comes_page_after_page(services, alice, db_session):
    films = [film(number, times=1) for number in range(1, 81)]
    holds(services, *films)
    await remember(db_session, *(play(one, ago=number) for number, one in enumerate(films)))
    pages = [await open_page(alice, HISTORY, page=number) for number in (1, 2, 3)]
    assert [[one["title"] for one in page["items"]] for page in pages] == [
        [one["Name"] for one in films[:40]], [one["Name"] for one in films[40:]], [],
    ]
    assert [(page["page"], page["has_more"]) for page in pages] == [(1, True), (2, False), (3, False)]  # the second one is full


@both_pages
@each_failure
async def test_a_media_server_that_fails_leaves_the_page_standing(services, alice, db_session, page, failure):
    """Nothing is known of the titles: no card, rather than one that opens nothing."""
    services.gives |= dict.fromkeys(("/Items", HER_ITEMS, "/Shows/s1/Episodes", "/System/Info"), failure)
    await remember(db_session, play(film(1)), play(episode(1, 1), ago=1))
    assert await _shown(alice, page) == []


@each_failure
async def test_a_series_whose_episodes_do_not_come_is_not_told_watched(services, alice, db_session, failure):
    story = episode(1, 1, times=1)
    holds(services, series(1), episodes=[story])
    services.gives |= {"/Shows/s1/Episodes": failure, "/System/Info": failure}
    await remember(db_session, play(story))
    [card] = (await open_page(alice))["recent_watches"]
    assert (card["watch_status"], card["emby_url"]) == ("in_progress", "http://emby.test/web/index.html#!/item?id=s1")


async def test_what_somebody_else_watched_is_not_shown(services, alice, db_session):
    holds(services, film(1, times=1))
    await remember(db_session, play(film(1), user_id="u2", user_name="bob"))
    assert await _shown(alice, "profile") == await _shown(alice, HISTORY) == []


@both_pages
async def test_two_titles_of_one_name_are_two(services, alice, db_session, page):
    """A film and its remake, a film and a series: a title is known by its number."""
    same = {"Name": "Same Name"}
    films, shows = [film(1, times=1, **same), film(2, **same)], [series(1, **same), series(2, **same)]
    stories = [episode(1, 1, times=1), episode(2, 1)]
    holds(services, *films, *shows, episodes=stories)
    await remember(
        db_session, play(films[0]), play(films[1], ago=1, watched=0.5),
        *(play(story, ago=2 + ago, series_name="Same Name", series_id=f"s{ago + 1}") for ago, story in enumerate(stories)),
        play(films[0], ago=9),
    )
    assert await _shown(alice, page) == [("Same Name", "watched"), ("Same Name", "in_progress")] * 2


@both_pages
async def test_a_series_is_not_taken_for_the_one_whose_name_holds_its_own(services, alice, db_session, page):
    story = episode(1, 1, times=1)
    holds(services, series(5, Name="Test Show 1 Again"), series(1), episodes=[story])
    await remember(db_session, play(story))
    shown = (await open_page(alice))["recent_watches"] if page == "profile" else (await open_page(alice, page))["items"]
    assert [(one["tmdb_id"], one["watch_status"]) for one in shown] == [(1, "watched")]


@both_pages
@pytest.mark.parametrize("held", ["tmdb:1", "gone", "s1"])
async def test_a_series_is_found_by_the_id_its_play_bears_else_by_its_name(services, alice, db_session, page, held):
    """Renamed since, its id still tells. Made again there, its name does."""
    story = episode(1, 1, times=1)
    holds(services, series(1, **({"Name": "Renamed Since"} if held == "s1" else {})), episodes=[story])
    await remember(db_session, play(story, series_id=held))
    assert await _shown(alice, page) == [("Test Show 1", "watched")]


@both_pages
async def test_what_the_admin_left_out_of_the_statistics_is_not_shown(services, alice, db_session, page):
    db_session.add(Setting(key="stats.exclusions", value='[{"mode": "exact", "value": "Test Movie 1"}]'))
    holds(services, film(1, times=1), film(2, times=1))
    await remember(db_session, play(film(1)), play(film(2), ago=1))
    assert await _shown(alice, page) == [("Test Movie 2", "watched")]


@both_pages
async def test_a_film_the_media_server_says_nothing_of_is_told_by_its_plays(services, alice, db_session, page):
    films = [film(1), film(2)]
    holds(services, *films)
    services.gives[HER_ITEMS] = 404
    await remember(db_session, play(films[0]), play(films[1], ago=1, watched=0.5))
    assert await _shown(alice, page) == [("Test Movie 1", "watched"), ("Test Movie 2", "in_progress")]


async def test_a_title_opened_by_mistake_is_not_among_the_last_ones(services, alice, db_session):
    """Unless the media server says it was watched: marked as seen there, or finished elsewhere."""
    films = [film(1), film(2, times=1), film(3)]
    stories = [episode(1, 1), episode(2, 1, times=1)]
    holds(services, *films, series(1), series(2), episodes=stories)
    await remember(
        db_session, *(play(one, ago=ago, watched=0) for ago, one in enumerate(films[:2])),
        # Imported, that lasted a few seconds.
        play(films[2], ago=3, watched=0.001, duration_ticks=0),
        *(play(story, ago=4 + ago, watched=0) for ago, story in enumerate(stories)),
    )
    assert await _shown(alice, "profile") == [("Test Movie 2", "watched"), ("Test Show 2", "watched")]

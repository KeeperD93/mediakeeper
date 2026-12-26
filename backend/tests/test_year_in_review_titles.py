"""A title of the year is known by its number: two copies of a film are one, two series of one name are two."""
import pytest

from models.portal.removed_title import RemovedTitle
from services.portal.year_in_review import _figures
from tests._portal_profile_helpers import make_portal_user
from tests._year_in_review_helpers import (
    HOUR,
    episode,
    imported,
    in_index,
    play,
    review_of,
    set_clock,
    utc,
)


@pytest.fixture
async def alice(db_session, monkeypatch):
    set_clock(monkeypatch, _figures, utc(2026, 6, 15, 12))
    return await make_portal_user(db_session, username="alice")


def _told(line: dict) -> tuple:
    return line["title"], line["tmdb_id"], line["emby_item_id"]


def _removed(db, item_id: str, tmdb_id: int, title: str) -> None:
    media_type = "tv" if item_id.startswith("show") else "movie"
    db.add(RemovedTitle(emby_item_id=item_id, tmdb_id=tmdb_id, media_type=media_type, title=title, removed_at=utc(2025, 6, 1)))


async def test_two_series_of_one_name_each_keep_their_time_their_page_and_their_poster(db_session, alice):
    for number in range(1, 5):
        episode(db_session, utc(2025, 1, number), show=1, number=number, series_name="Same Show")
    episode(db_session, utc(2025, 12, 1), show=2, series_name="Same Show")
    in_index(db_session, "show-1", 201, "Same Show", production_year=1999)
    in_index(db_session, "show-2", 202, "Same Show", production_year=2023)

    review = await review_of(db_session, alice, 2025)

    old, new = ("Same Show", 201, "show-1"), ("Same Show", 202, "show-2")
    assert [(_told(show), show["minutes"], show["seen"]) for show in review["top_series"]] == [(old, 240, 4), (new, 60, 1)]
    assert [_told(review["months"][month]["title"]) for month in (0, 11)] == [old, new]
    assert _told(review["records"]["first_title"]["title"]) == old
    assert _told(review["roots"]["oldest"]["title"]) == old


async def test_two_copies_of_a_film_are_one_film(db_session, alice):
    """In 4K and in 1080p, or renamed in between: the name is the latest."""
    play(db_session, utc(2025, 3, 1), film=1, item_name="Test Movie")
    play(db_session, utc(2025, 4, 1), film=2, item_name="Test Movie: The Return")
    play(db_session, utc(2025, 5, 1), film=3, seconds=HOUR + 60)
    in_index(db_session, "film-1", 101, "Test Movie")
    in_index(db_session, "film-2", 101, "Test Movie: The Return")
    in_index(db_session, "film-3", 103, "Test Movie 3")

    review = await review_of(db_session, alice, 2025)

    assert [(_told(film), film["minutes"], film["seen"]) for film in review["top_movies"]] == [
        (("Test Movie: The Return", 101, "film-2"), 120, 2), (("Test Movie 3", 103, "film-3"), 61, 1),
    ]
    rewatched = review["records"]["rewatched"]
    assert (_told(rewatched["title"]), rewatched["times"]) == (("Test Movie: The Return", 101, "film-2"), 2)


async def test_a_title_shows_the_poster_of_a_copy_still_there(db_session, alice):
    play(db_session, utc(2025, 3, 1), film=1, item_name="Test Movie")
    play(db_session, utc(2025, 4, 1), film=2, item_name="Test Movie")
    in_index(db_session, "film-1", 101, "Test Movie")
    _removed(db_session, "film-2", 101, "Test Movie")

    [film] = (await review_of(db_session, alice, 2025))["top_movies"]

    assert (_told(film), film["poster_url"]) == (("Test Movie", 101, "film-1"), "/api/emby/image/film-1?type=Primary")


async def test_a_play_nobody_knows_the_number_of_goes_to_the_one_series_of_its_name(db_session, alice):
    """Imported, or from a media server installed again since. With two of that name, nobody can tell which."""
    episode(db_session, utc(2025, 1, 1), show=1, series_name="Test Show")
    imported(db_session, utc(2025, 1, 2), film=9, item_type="Episode", series_name="Test Show", seconds=2 * HOUR)
    in_index(db_session, "show-1", 201, "Test Show")

    [show] = (await review_of(db_session, alice, 2025))["top_series"]
    assert (_told(show), show["minutes"]) == (("Test Show", 201, "show-1"), 180)

    episode(db_session, utc(2025, 2, 1), show=2, series_name="Test Show")
    in_index(db_session, "show-2", 202, "Test Show")
    shows = (await review_of(db_session, alice, 2025))["top_series"]
    assert {show["tmdb_id"]: show["minutes"] for show in shows} == {None: 120, 201: 60, 202: 60}


async def test_a_film_whose_first_copy_is_forgotten_is_the_only_film_of_its_name(db_session, alice):
    """Its file was replaced before the library kept what leaves it. With two of that name, nobody can tell which."""
    imported(db_session, utc(2025, 1, 2), film=9, item_name="Test Movie", seconds=2 * HOUR, runtime_ticks=2 * HOUR * 10_000_000)
    play(db_session, utc(2025, 3, 1), film=1, item_name="Test Movie")
    in_index(db_session, "film-1", 101, "Test Movie")

    review = await review_of(db_session, alice, 2025)
    assert [(_told(film), film["minutes"], film["seen"]) for film in review["top_movies"]] == [(("Test Movie", 101, "film-1"), 180, 2)]
    assert review["records"]["rewatched"]["times"] == 2

    play(db_session, utc(2025, 4, 1), film=2, item_name="Test Movie")
    in_index(db_session, "film-2", 102, "Test Movie")
    films = (await review_of(db_session, alice, 2025))["top_movies"]
    assert {film["tmdb_id"]: film["minutes"] for film in films} == {None: 120, 101: 60, 102: 60}


async def test_titles_nobody_knows_are_told_by_their_name(db_session, alice):
    for film, hours in ((1, 1), (2, 3), (3, 1), (4, 1), (5, 1), (6, 1)):
        play(db_session, utc(2025, 3, film), film=film, seconds=hours * HOUR)
    episode(db_session, utc(2025, 4, 1), show=1, series_name="Test Show")
    episode(db_session, utc(2025, 4, 2), show=2, series_name="Test Show")

    review = await review_of(db_session, alice, 2025)

    # Those most time went to, then by name: five of them.
    assert [film["title"] for film in review["top_movies"]] == [f"Test Movie {film}" for film in (2, 1, 3, 4, 5)]
    assert [(show["title"], show["minutes"]) for show in review["top_series"]] == [("Test Show", 120)]

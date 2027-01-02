"""Where a title is put away: in the folder it has, or in one named as its neighbours are."""
from pathlib import Path

import pytest

from services import media_manager
from services.file_manager import _home
from tests._media_helpers import write_file

pytestmark = pytest.mark.asyncio
ROUTE = "/api/media/homes"
SHOW = {"title": "Test Show", "year": 2005, "is_series": True, "season": 2}
FILM = {"title": "Test Movie", "year": 2019, "is_series": False, "season": None}


@pytest.fixture
def media(monkeypatch, tmp_path) -> Path:
    """Where files arrive, and the two places they go to."""
    root = tmp_path.resolve()
    places = ("downloads", "series", "films")
    for name in places:
        (root / name).mkdir()
    monkeypatch.setattr(
        media_manager.categories, "_categories_cache", [{"key": one, "label": one, "path": str(root / one)} for one in places],
    )
    return root


def _fill(media: Path, *paths: str) -> None:
    for path in paths:
        write_file(media / path, "")


def _asked(*titles: dict, here: str = "downloads", new_series: str | None = "series", new_films: str | None = "films") -> dict:
    """``new_series`` and ``new_films``: where those that have no folder yet go."""
    return {"titles": [{"place": new_series if one["is_series"] else new_films} | one for one in titles], "here": here}


async def _homes(client, media: Path, *titles: dict, **more) -> list[tuple[str, bool, bool]]:
    answer = await client.post(ROUTE, json=_asked(*titles, **more), headers={"x-mk-locale": "fr"})
    assert answer.status_code == 200, answer.text
    homes = answer.json()
    assert all(media / home["place"] / home["inside"] == Path(home["folder"]) for home in homes)
    return [(Path(one["folder"]).relative_to(media).as_posix(), one["is_there"], one["is_known"]) for one in homes]


@pytest.mark.parametrize(("there", "home"), [
    # Its season is there, whatever the folder is called.
    ("series/Test Show (2005)/Season 2/a.mkv", ("series/Test Show (2005)/Season 2", True, True)),
    ("series/test.show/S02/a.mkv", ("series/test.show/S02", True, True)),
    ("series/Test Show (2005) [tmdbid-1]/S02/a.mkv", ("series/Test Show (2005) [tmdbid-1]/S02", True, True)),
    # Named as its other seasons, as its neighbours, or in the language of the titles.
    ("series/Test Show/Season 1/a.mkv", ("series/Test Show/Season 2", False, True)),
    ("series/Test Show/S01/a.mkv", ("series/Test Show/S02", False, True)),
    ("series/Another/Staffel 01/a.mkv", ("series/Test Show (2005)/Staffel 02", False, False)),
    ("series/Another/Another S01/a.mkv", ("series/Test Show (2005)/Saison 02", False, False)),
    ("series/a.mkv", ("series/Test Show (2005)/Saison 02", False, False)),
    # A mark of another language is not that of these files, which tell none.
    ("series/Test Show/Season 1 (MULTI)/a.mkv", ("series/Test Show/Season 2", False, True)),
    # One folder by season, side by side.
    ("series/Test Show S02/a.mkv", ("series/Test Show S02", True, True)),
    ("series/Test Show S01/a.mkv", ("series/Test Show S02", False, False)),
    ("series/Test Show - Season 1/a.mkv", ("series/Test Show - Season 2", False, False)),
    ("series/Test.Show.S01.1080p-TEAM/a.mkv", ("series/Test Show (2005)/Saison 02", False, False)),
    # Without any folder for its seasons: where the others are.
    ("series/Test Show (2005)/Test Show - S02E01.mkv", ("series/Test Show (2005)", True, True)),
    ("series/Test Show (2005)/Test Show - S01E01.mkv", ("series/Test Show (2005)", True, True)),
    # Another show of this name is not it.
    ("series/Test Show (1963)/Season 1/a.mkv", ("series/Test Show (2005)/Season 2", False, False)),
    # It is where somebody put it, not where series usually go.
    ("films/Test Show (2005)/Season 1/a.mkv", ("films/Test Show (2005)/Season 2", False, True)),
])
async def test_a_season_goes_where_its_show_is(authed_client, media, there, home):
    _fill(media, there)
    assert await _homes(authed_client, media, SHOW) == [home]


async def test_the_folder_of_the_show_comes_before_that_of_a_release(authed_client, media):
    _fill(media, "series/Alpha.Show.2005.1080p/S02/a.mkv", "series/Test Show/Season 2/a.mkv")
    shows = SHOW | {"original": "Alpha Show"}
    assert await _homes(authed_client, media, shows) == [("series/Test Show/Season 2", True, True)]
    # And the one that says its year, before the one that does not.
    _fill(media, "series/Test Show (2005)/Season 2/a.mkv")
    assert await _homes(authed_client, media, shows) == [("series/Test Show (2005)/Season 2", True, True)]


async def test_seasons_are_counted_as_the_first_one_is(authed_client, media):
    _fill(media, "series/Test Show/Season 10/a.mkv", "series/Test Show/Season 1/a.mkv")
    assert await _homes(authed_client, media, SHOW) == [("series/Test Show/Season 2", False, True)]


async def test_a_release_that_has_just_arrived_is_no_place_to_put_it_away(authed_client, media):
    _fill(media, "downloads/Test.Show.S02.1080p/a.mkv", "downloads/Test.Show.1080p.x264/a.mkv", "downloads/Test.Movie.2019.1080p/b.mkv")
    assert await _homes(authed_client, media, SHOW, FILM) == [
        ("series/Test Show (2005)/Saison 02", False, False), ("films/Test Movie (2019)", False, False),
    ]


async def test_a_show_stays_in_the_place_it_is_already_in(authed_client, media):
    """Kept twice, in two qualities: the one of the place that is open."""
    for place in ("downloads", "films", "series"):
        _fill(media, f"{place}/Test Show (2005) {{tvdb-1}}/Season 2/a.mkv")
    for here in ("downloads", "films", "series"):
        assert await _homes(authed_client, media, SHOW, here=here) == [(f"{here}/Test Show (2005) {{tvdb-1}}/Season 2", True, True)]


@pytest.mark.parametrize(("there", "home"), [
    (["films/Test Movie (2019)/old.avi"], ("films/Test Movie (2019)", True, True)),
    (["films/Another (2001)/a.mkv", "films/Third (2002)/b.mkv"], ("films/Test Movie (2019)", False, False)),
    (["films/Another (2001).mkv", "films/Third (2002).mkv"], ("films", True, False)),
    ([], ("films/Test Movie (2019)", False, False)),
    # Known by the title of its own country.
    (["films/Film d'essai (2019)/old.avi"], ("films/Film d'essai (2019)", True, True)),
])
async def test_a_film_follows_the_habit_of_the_place(authed_client, media, there, home):
    _fill(media, *there)
    assert await _homes(authed_client, media, FILM | {"original": "Film d'essai"}) == [home]


async def test_the_names_no_disk_takes_are_written_otherwise(authed_client, media):
    [home] = await _homes(authed_client, media, SHOW | {"title": "Test: The / Show?", "season": None})
    assert home == ("series/Test - The Show (2005)", False, False)


async def test_a_title_made_of_signs_is_not_any_other(authed_client, media):
    _fill(media, "films/!!! (2019)/a.mkv", "films/$$$ (2019)/a.mkv")
    assert await _homes(authed_client, media, FILM | {"title": "$$$"}) == [("films/$$$ (2019)", True, True)]


async def test_the_place_of_a_new_title_is_the_one_that_looks_like_it(authed_client, media):
    """Nobody said where new series and new films go: the folders do."""
    unsaid = {"new_series": None, "new_films": None}
    # Nothing tells them apart: rather not where files arrive.
    assert await _homes(authed_client, media, SHOW, **unsaid) == [("series/Test Show (2005)/Saison 02", False, False)]
    _fill(
        media, "downloads/Another.Show.S01.1080p/a.mkv", "downloads/Another.Movie.2001.1080p/b.mkv",
        *(f"series/Kept {number}/c.mkv" for number in (1, 2, 3, 4)), *(f"series/Another Movie {number} (2001)/c.mkv" for number in (1, 2, 3)), *(f"films/Another {number} (1999)/Season 1/d.mkv" for number in (1, 2, 3, 4)),
    )
    assert await _homes(authed_client, media, SHOW, FILM, **unsaid) == [
        ("films/Test Show (2005)/Season 2", False, False), ("series/Test Movie (2019)", False, False),
    ]


async def test_the_first_show_does_not_go_with_the_films(authed_client, media):
    """Of a new library: the place of the shows is still empty."""
    _fill(media, *(f"films/Film {n} (1999)/a.mkv" for n in range(3)))
    unsaid = {"new_series": None, "new_films": None}
    for order in (1, -1):
        media_manager.categories._categories_cache[:] = media_manager.categories._categories_cache[::order]
        assert await _homes(authed_client, media, SHOW, **unsaid) == [("series/Test Show (2005)/Saison 02", False, False)]


async def test_a_place_that_cannot_be_read_stops_nothing(authed_client, media):
    (media / "films").rmdir()
    answer = await authed_client.post(ROUTE, json=_asked(SHOW, FILM))
    assert [home and home["place"] for home in answer.json()] == ["series", None]


@pytest.mark.parametrize("field", ["here", "new_films"])
async def test_a_place_that_is_not_in_the_list_is_refused(authed_client, media, field):
    answer = await authed_client.post(ROUTE, json=_asked(FILM, **{field: "gone"}))
    assert (answer.status_code, answer.json()["detail"]) == (404, "category_not_found")


async def test_only_an_administrator_asks(client, media):
    assert (await client.post(ROUTE, json=_asked(FILM))).status_code == 401


@pytest.mark.parametrize(("there", "audio", "season"), [
    ("Season 01 (MULTI)", "MULTI VFF", "Season 02 (MULTI)"),
    ("Season 01 (MULTI)", "VOSTFR", "Season 02 (VOSTFR)"),
    ("Season 01 (MULTI)", "FRENCH", "Season 02 (VF)"),
    ("S01 [VFF VO]", "MULTI", "S02 [MULTI]"),
    # Where no season is marked, this one is not either.
    ("Season 01", "MULTI", "Season 02"),
    # What the other one says of itself is its own.
    ("Season 1 (Uncut)", "MULTI", "Season 2"),
    ("Season 1 - The House", "MULTI", "Season 2"),
    ("1. Staffel", "MULTI", "2. Staffel"),
])
async def test_the_folder_of_a_season_is_marked_with_its_own_language(authed_client, media, there, audio, season):
    _fill(media, f"series/Test Show/{there}/a.mkv", "series/Test Show/backdrops/theme.mp4")
    [home] = await _homes(authed_client, media, SHOW | {"audio": audio})
    assert home == (f"series/Test Show/{season}", False, True)


@pytest.mark.parametrize(("there", "season"), [
    ("Season 01 (2019)", "Season 02"), ("Season 1 (1080p)", "Season 2"), ("Season 01 [2019] (MULTI)", "Season 02 (MULTI)"),
])
async def test_only_the_number_of_the_season_changes(authed_client, media, there, season):
    _fill(media, f"series/Test Show/{there}/a.mkv")
    [home] = await _homes(authed_client, media, SHOW | {"audio": "MULTI"})
    assert home == (f"series/Test Show/{season}", False, True)


async def test_a_film_does_not_go_in_the_show_of_its_title(authed_client, media):
    _fill(media, "series/Test Movie/Season 1/a.mkv", "films/Another (2001)/a.mkv")
    assert await _homes(authed_client, media, FILM) == [("films/Test Movie (2019)", False, False)]


async def test_a_folder_that_arrives_under_the_very_title_is_put_away_all_the_same(authed_client, media):
    _fill(media, "downloads/Test Show/a.mkv", "series/Another/Season 1/a.mkv")
    assert await _homes(authed_client, media, SHOW) == [("series/Test Show (2005)/Season 2", False, False)]
    _fill(media, "series/Test Show (2005)/Season 1/a.mkv")
    assert await _homes(authed_client, media, SHOW) == [("series/Test Show (2005)/Season 2", False, True)]


async def test_a_show_without_folders_is_given_one_where_the_others_have_some(authed_client, media):
    _fill(media, "series/Test Show (2005)/Test Show - S01E01.mkv", "series/Another/Season 1/a.mkv")
    assert await _homes(authed_client, media, SHOW) == [("series/Test Show (2005)/Season 2", False, True)]


async def test_a_place_full_of_films_is_read_once_for_them_all(authed_client, media, monkeypatch):
    read = []
    monkeypatch.setattr(_home, "_is_link", lambda one: read.append(one) or False)
    _fill(media, *(f"films/Film {n} (1999).mkv" for n in range(5)))
    homes = await _homes(authed_client, media, *(FILM | {"title": f"New {n}"} for n in range(20)))
    assert (len(homes), len(read)) == (20, 5)


async def test_films_side_by_side_tell_their_place_whatever_the_order_of_the_places(authed_client, media):
    _fill(media, *(f"films/Movie {n} (200{n}).mkv" for n in range(5)))
    # Shows whose seasons are not read as such look like films in their folders.
    _fill(media, *(f"series/Show {n} (200{n})/backdrops/theme.mp4" for n in range(8)), "series/Show 9 (2009)/Season 1/a.mkv")
    assert await _homes(authed_client, media, FILM, new_films=None) == [("films", True, False)]


def _shows(count: int = 13) -> list[str]:
    return [f"series/Kept {number}/Season 1/a.mkv" for number in range(count)]


async def test_a_download_with_the_folder_of_its_season_is_put_away_all_the_same(authed_client, media):
    """Another one came with its seasons: shows only go through there."""
    _fill(media, "downloads/Test Show/Test Show - S02E01.avi", "downloads/A.Whole.Show-TEAM/Season 1/x.S01E01.mkv", *_shows())
    unsaid = {"new_series": None}
    assert await _homes(authed_client, media, SHOW, **unsaid) == [("series/Test Show (2005)/Season 2", False, False)]
    _fill(media, "series/Test Show (2005)/Season 1/a.mkv")
    assert await _homes(authed_client, media, SHOW, **unsaid) == [("series/Test Show (2005)/Season 2", False, True)]


@pytest.mark.parametrize("film", ["films/Test Show/Test.Show.1996.1080p.mkv", "films/Test Show/Test Show.mkv"])
async def test_a_show_does_not_go_in_the_folder_of_the_film_of_its_title(authed_client, media, film):
    _fill(media, film, *_shows(2))
    assert await _homes(authed_client, media, SHOW) == [("series/Test Show (2005)/Season 2", False, False)]
    _fill(media, "series/Test Show (2005)/Season 1/a.mkv")
    assert await _homes(authed_client, media, SHOW) == [("series/Test Show (2005)/Season 2", False, True)]
    # All in one place, they are side by side.
    _fill(media, "series/Test Show/Test Show.mkv")
    assert await _homes(authed_client, media, SHOW) == [("series/Test Show (2005)/Season 2", False, True)]


@pytest.mark.parametrize(("there", "home"), [
    # Of two places that have it: the one with its seasons, then the one of its year, then the one that is no release.
    (["films/Test Show/b.mkv", "series/Test Show/Season 1/a.mkv"], "series/Test Show/Season 2"),
    (["films/Test Show/Season 1/b.mkv", "series/Test Show (2005)/Season 1/a.mkv"], "series/Test Show (2005)/Season 2"),
    (["films/Test.Show.S02.1080p-TEAM/a.mkv", "series/Test Show/Specials/a.mkv"], "series/Test Show/Saison 02"),
])
async def test_of_two_places_the_likeliest_is_taken(authed_client, media, there, home):
    _fill(media, *there)
    assert await _homes(authed_client, media, SHOW) == [(home, False, True)]


async def test_shows_without_folders_for_their_seasons_tell_their_place_too(authed_client, media):
    """Their episodes are straight in them: no show there is taken for a film, nor sent elsewhere."""
    flat = [f"series/Kept {n} (200{n})/Kept {n} - S01E01.mkv" for n in range(6)]
    _fill(media, *flat, "series/Test Show (2005)/Test Show - S02E01.mkv", "films/Another (2001)/a.mkv", "downloads/x.mkv")
    unsaid = {"new_series": None, "new_films": None}
    new = {"title": "New Show", "year": 2020, "is_series": True, "season": 1}
    for here in ("downloads", "series"):
        assert await _homes(authed_client, media, SHOW | {"season": None}, new | {"season": None}, FILM, here=here, **unsaid) == [
            ("series/Test Show (2005)", True, True), ("series/New Show (2020)", False, False), ("films/Test Movie (2019)", False, False),
        ]


async def test_a_film_does_not_go_with_the_episodes_of_its_title(authed_client, media):
    _fill(media, "series/Test Movie/Test Movie - S01E01.mkv", "films/Another (2001)/a.mkv")
    assert await _homes(authed_client, media, FILM) == [("films/Test Movie (2019)", False, False)]

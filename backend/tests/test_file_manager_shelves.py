"""Titles kept by letter, by year, by genre or by collection: each is found on its shelf, and a new one goes to its own."""
import pytest

from services import media_manager
from tests.test_file_manager_home import FILM, SHOW, _fill, _homes, media  # noqa: F401

pytestmark = pytest.mark.asyncio


def _film(name: str) -> str:
    return f"{name}/{name}.mkv"


@pytest.mark.parametrize(("there", "home"), [
    # By letter, in folders or side by side. Its own shelf is made when there is none.
    ([f"T/{_film('Tenth Film (1999)')}"], ("T/Test Movie (2019)", False, False)),
    ([f"A/{_film('Another (1999)')}"], ("T/Test Movie (2019)", False, False)),
    ([f"a/{_film('Another (1999)')}"], ("t/Test Movie (2019)", False, False)),
    (["A/Another (1999).mkv", "S/Some Film (2001).mkv"], ("T", False, False)),
    (["A/Another (1999).mkv", "T/Tenth Film (1999).mkv"], ("T", True, False)),
    ([f"A-M/{_film('Another (1999)')}", f"N-Z/{_film('Some Film (2001)')}"], ("N-Z/Test Movie (2019)", False, False)),
    (["S/note.txt", "T/note.txt"], ("T/Test Movie (2019)", False, False)),
    (["2012/note.txt"], ("Test Movie (2019)", False, False)),
    # How the others are cut is not told.
    ([f"A-F/{_film('Another (1999)')}"], ("Test Movie (2019)", False, False)),
    # By year.
    ([f"2001/{_film('Some Film (2001)')}"], ("2019/Test Movie (2019)", False, False)),
    ([f"2010-2019/{_film('Some Film (2011)')}"], ("2010-2019/Test Movie (2019)", False, False)),
    ([f"2010s/{_film('Some Film (2011)')}", f"1990s/{_film('Another (1999)')}"], ("2010s/Test Movie (2019)", False, False)),
    # By genre or by collection: the one that is there is found, and a new one goes beside them.
    ([f"Action/{_film('Test Movie (2019)')}", f"Comedy/{_film('Some Film (2001)')}"], ("Action/Test Movie (2019)", True, True)),
    ([f"Action/{_film('Another (1999)')}", f"Comedy/{_film('Some Film (2001)')}"], ("Test Movie (2019)", False, False)),
    (["Action/Test Movie (2019).mkv", "Action/Another (1999).mkv"], ("Action", True, False)),
    ([f"Test Movie/{_film('Test Movie (1984)')}", f"Test Movie/{_film('Test Movie (2019)')}"], ("Test Movie/Test Movie (2019)", True, True)),
    # Most titles are beside the only shelf there is.
    ([f"A/{_film('Another (1999)')}", *map(_film, ("Some Film (2001)", "Tenth Film (1999)"))], ("Test Movie (2019)", False, False)),
    # No shelf: a film of that name, two cuts of one film, a film that bears a year or a letter, a release.
    (["Test Movie/Test Movie.mkv"], ("Test Movie", True, True)),
    (["Test Movie/Test Movie (2019).mkv", "Test Movie/Test Movie (2019) - Director's Cut.mkv"], ("Test Movie", True, True)),
    (["1917/1917.mkv"], ("Test Movie (2019)", False, False)),
    (["M/M.mkv", "Some Film (2001)/a.mkv"], ("Test Movie (2019)", False, False)),
    (["Complete/Test.Movie.2019.1080p-TEAM/a.mkv"], ("Test Movie (2019)", False, False)),
])
async def test_a_film_goes_on_its_shelf(authed_client, media, there, home):  # noqa: F811
    _fill(media, *(f"films/{one}" for one in there))
    inside, *rest = home
    assert await _homes(authed_client, media, FILM) == [(f"films/{inside}", *rest)]


@pytest.mark.parametrize(("there", "home"), [
    (["T/Test Show (2005)/Season 1/a.mkv"], ("T/Test Show (2005)/Season 2", False, True)),
    # Named as the seasons of the others are, wherever these are.
    (["A/Another Show/S01/a.mkv"], ("T/Test Show (2005)/S02", False, False)),
    (["Cartoons/Test Show/Season 2/a.mkv", "Cartoons/Another Show/Season 1/a.mkv"], ("Cartoons/Test Show/Season 2", True, True)),
    (["T/Test Show S02/a.mkv", "T/Test Show S01/a.mkv", "A/Another Show/Season 1/a.mkv"], ("T/Test Show S02", True, True)),
    # The parts of a show are no titles, nor is a show a shelf.
    (["Test Show/The First Arc/Test Show - 01.mkv", "Test Show/The Second Arc/Test Show - 02.mkv"], ("Test Show/Saison 02", False, True)),
    (["T/Season 1/a.mkv"], ("Test Show (2005)/Season 2", False, False)),
])
async def test_a_season_goes_where_its_show_is_shelved(authed_client, media, there, home):  # noqa: F811
    _fill(media, *(f"series/{one}" for one in there))
    inside, *rest = home
    assert await _homes(authed_client, media, SHOW) == [(f"series/{inside}", *rest)]


@pytest.mark.parametrize(("there", "title", "shelf"), [
    (["A/Another (1999)"], "Élan", "E"),
    (["A/Another (1999)"], "300", "0-9"),
    (["#/12 Films (1999)", "A/Another (1999)"], "300", "#"),
    (["A/Another (1999)"], "...", None),
    (["T/The Another (1999)"], "The Movie", "T"),
    (["A/The Another (1999)", "L/Les Louves (1999)"], "The Movie", "M"),
    (["B/L'Ballon (1999)"], "Le Film", "F"),
])
async def test_the_letter_is_that_most_titles_are_kept_by(authed_client, media, there, title, shelf):  # noqa: F811
    _fill(media, *(f"films/{one}/a.mkv" for one in there))
    [(home, *_)] = await _homes(authed_client, media, FILM | {"title": title})
    assert home.split("/")[1:-1] == ([shelf] if shelf else [])


async def test_a_place_inside_another_is_no_shelf_of_it(authed_client, media, monkeypatch):  # noqa: F811
    """Some add the folder that holds the others: a new title still goes to the place of its kind."""
    places = [{"key": one, "label": one, "path": str(media / one)} for one in (".", "downloads", "films", "series")]
    monkeypatch.setattr(media_manager.categories, "_categories_cache", places)
    _fill(media, "films/Another (1999)/a.mkv", "films/Some Film (2001)/a.mkv")
    [(home, *_)] = await _homes(authed_client, media, FILM, new_films=None)
    assert home == "films/Test Movie (2019)"


async def test_shelves_tell_what_a_place_is_for(authed_client, media):  # noqa: F811
    _fill(media, "films/T/Tenth Film (1999)/a.mkv", "series/A/Another Show/Season 1/a.mkv")
    nobody_said = {"new_series": None, "new_films": None}
    homes = await _homes(authed_client, media, SHOW, FILM, **nobody_said)
    assert [one[0] for one in homes] == ["series/T/Test Show (2005)/Season 2", "films/T/Test Movie (2019)"]

"""The same episode or film, already in its place under another name: told before a second one is put beside it."""
from string import ascii_letters

import pytest

from services.file_manager import _already as _already_there
from tests._media_helpers import write_file
from tests.test_file_manager_home import FILM, SHOW, _fill, media  # noqa: F401

pytestmark = pytest.mark.asyncio
ROUTE = "/api/media/already"


async def _already(client, media, folder: str, title: dict, name: str = "New.mkv", **more) -> list[str]:  # noqa: F811
    file = {"path": str(media / "downloads/a.mkv"), "folder": str(media / folder), "name": name, "title": title} | more
    answer = await client.post(ROUTE, json={"files": [file]})
    assert answer.status_code == 200, answer.text
    return [one["name"] for one in answer.json()[0]]


@pytest.mark.parametrize(("there", "is_it"), [
    ("Test Show - S02E05 - Title.avi", True), ("2x05.mkv", True), ("test.show.s02e04-e05.720p.mkv", True), ("Episode 5.mkv", True),
    ("Test Show - S02E06.mkv", False), ("Test Show - S01E05.mkv", False), ("Test Show - S02E05-trailer.mkv", False),
    ("Test Show - S02E05.fr.srt", False),
    # The one that has its very name is compared with it as it goes there.
    ("New.mkv", False),
])
async def test_an_episode_that_is_there_under_another_name(authed_client, media, there, is_it):  # noqa: F811
    _fill(media, f"series/Test Show (2005)/Season 2/{there}")
    told = await _already(authed_client, media, "series/Test Show (2005)/Season 2", SHOW, first=5, last=5)
    assert told == ([there] if is_it else [])


async def test_the_very_name_a_folder_above_is_told_too(authed_client, media):  # noqa: F811
    """Nothing is in the way there: nobody would hear of it, and there would be two."""
    _fill(media, "series/Test Show/Test Show - S02E05.mkv", "films/Test Movie (2019).mkv")
    name = "Test Show - S02E05.mkv"
    assert await _already(authed_client, media, "series/Test Show/Season 2", SHOW, name=name, first=5) == [name]
    name = "Test Movie (2019).mkv"
    assert await _already(authed_client, media, "films/Test Movie (2019)", FILM, name=name) == [name]


async def test_bare_numbers_are_read_together(authed_client, media):  # noqa: F811
    _fill(media, *(f"series/Test Show/Season 2/0{n}.mkv" for n in (4, 5, 6)))
    assert await _already(authed_client, media, "series/Test Show/Season 2", SHOW, first=5, last=6) == ["05.mkv", "06.mkv"]


async def test_an_episode_kept_beside_the_folder_to_make(authed_client, media):  # noqa: F811
    """Its show has no folder for its seasons yet, or keeps them side by side, as others do."""
    _fill(media, "series/Test Show/Test Show - S02E05.avi", "series/Test Show/Test Show - S03E05.avi", "series/Another S02E05.mkv")
    assert await _already(authed_client, media, "series/Test Show/Season 2", SHOW, first=5) == ["Test Show - S02E05.avi"]
    assert await _already(authed_client, media, "series/Test Show S02", SHOW, first=5) == []


@pytest.mark.parametrize(("folder", "there", "is_it"), [
    ("films/Test Movie (2019)", "films/Test Movie (2019)/whatever.avi", True),
    ("films", "films/Test.Movie.2019.720p.mkv", True),
    ("films", "films/Test Movie.avi", True),
    ("films", "films/Test Movie (1984).mkv", False),
    ("films", "films/Another (2019).mkv", False),
    ("films/Test Movie (2019)", "films/Test Movie (2019)/Test Movie-trailer.mkv", False),
    # Loose, when this one gets a folder of its own.
    ("films/Test Movie (2019)", "films/Test Movie (2019).avi", True),
    ("films/Test Movie (2019)", "films/Test Movie (1984)/old.avi", False),
])
async def test_a_film_that_is_there_under_another_name(authed_client, media, folder, there, is_it):  # noqa: F811
    _fill(media, there)
    assert await _already(authed_client, media, folder, FILM) == ([there.rsplit("/", 1)[1]] if is_it else [])


@pytest.mark.parametrize(("arrives", "there", "is_it"), [
    ("Test.Movie.2019.CD2.avi", "Test Movie (2019) - CD1.avi", False), ("Test.Movie.2019.CD1.avi", "Test Movie (2019) - CD1.mkv", True),
    ("Test.Movie.2019.EXTENDED.mkv", "Test Movie (2019).mkv", False), ("Test.Movie.2019.mkv", "Test Movie (2019) Extended.mkv", False),
    ("Test.Movie.2019.EXTENDED.2160p.mkv", "Test Movie (2019) Extended.mkv", True),
    # Said twice by one, and once by the other.
    ("Test.Movie.2019.3D.HSBS.1080p.mkv", "Test Movie (2019) - 3D.avi", True), ("Test.Movie.2019.3D.mkv", "Test Movie (2019).mkv", False),
])
async def test_another_part_or_another_cut_is_not_the_same_film(authed_client, media, arrives, there, is_it):  # noqa: F811
    _fill(media, f"films/Test Movie (2019)/{there}")
    told = await _already(authed_client, media, "films/Test Movie (2019)", FILM, path=str(media / "downloads" / arrives))
    assert told == ([there] if is_it else [])


async def test_a_title_that_says_a_cut_is_none(authed_client, media):  # noqa: F811
    """Its first title does, and the file that is there bears the translated one."""
    _fill(media, "films/Le Dernier Montage (2019).avi")
    film = FILM | {"title": "Le Dernier Montage", "original": "The Final Cut"}
    path = str(media / "downloads/The.Final.Cut.2019.1080p.mkv")
    assert await _already(authed_client, media, "films", film, path=path) == ["Le Dernier Montage (2019).avi"]


async def test_half_of_a_double_episode_is_not_the_whole(authed_client, media):  # noqa: F811
    """Left out because of the half that is there, the other half would never come."""
    _fill(media, "series/Test Show/Season 2/Test Show - S02E05.mkv")
    asked = (authed_client, media, "series/Test Show/Season 2", SHOW)
    assert await _already(*asked, first=5, last=6) == []
    _fill(media, "series/Test Show/Season 2/Test Show - S02E06.mkv")
    assert await _already(*asked, first=5, last=6) == ["Test Show - S02E05.mkv", "Test Show - S02E06.mkv"]


async def test_hundreds_of_films_are_looked_for_at_once(authed_client, media, monkeypatch):  # noqa: F811
    _fill(media, *(f"films/Film {one * 3} (2001).mkv" for one in ascii_letters[:26]))
    read, read_title = [], _already_there.read_title
    monkeypatch.setattr(_already_there, "read_title", lambda name, ignored: read.append(name) or read_title(name, ignored))
    title = {"title": "Film ggg", "year": 2001, "is_series": False}
    files = [
        {"path": str(media / f"downloads/{n}.mkv"), "folder": str(media / "films"), "name": f"{n}.mkv", "title": title} for n in range(50)
    ]
    told = (await authed_client.post(ROUTE, json={"files": files})).json()
    assert [[one["name"] for one in there] for there in told] == [["Film ggg (2001).mkv"]] * 50
    # Each name once, and that of the folder.
    assert len(read) == 27


async def test_those_that_arrive_together_are_not_told_of_each_other(authed_client, media):  # noqa: F811
    """Nor is the file itself, when it is in its place already."""
    for name in ("a.S02E05.mkv", "b.S02E05.mkv"):
        write_file(media / "series/Test Show/Season 2" / name, "")
    home = media / "series/Test Show/Season 2"
    files = [
        {"path": str(home / name), "folder": str(home), "name": f"New {name}", "title": SHOW, "first": 5} for name in ("a.S02E05.mkv", "b.S02E05.mkv")
    ]
    assert (await authed_client.post(ROUTE, json={"files": files})).json() == [[], []]


async def test_nothing_out_of_the_media_is_told(authed_client, media, tmp_path):  # noqa: F811
    write_file(tmp_path.parent / "private" / "S02E05.mkv", "")
    for folder in ("../../private", "gone/away"):
        assert await _already(authed_client, media, folder, SHOW, first=5) == []


async def test_only_an_administrator_asks(client):
    assert (await client.post(ROUTE, json={"files": []})).status_code == 401

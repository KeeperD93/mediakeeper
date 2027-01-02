"""The same episode or film, already in its place under another name: told before a second one is put beside it."""
import pytest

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

"""The route that proposes names: the files of a real folder, and what is already beside them."""
import pytest

from tests._media_helpers import link_folder, single_media_root, write_file
from tests._names_bench import FakeTmdb, fake_tmdb  # noqa: F401 -- a fixture

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("fake_tmdb")]
ROUTE = "/api/media/naming/propose"


async def _ask(client, *paths, **asked):
    return await client.post(ROUTE, json={"files": [{"path": str(path)} for path in paths], **asked})


async def test_the_files_of_a_folder_are_given_their_names(authed_client, monkeypatch, tmp_path):
    season = single_media_root(monkeypatch, tmp_path) / "Test Show (2005)" / "Season 01"
    first, second = (write_file(season / f"show.s01e0{n}.mkv", "") for n in (1, 2))
    write_file(season / "Test Show - S01E02 - Part 1.2.mkv", "")

    answer = await _ask(authed_client, first.resolve(), second.resolve())

    assert answer.status_code == 200
    assert [(one["name"], one["state"], one["why"]) for one in answer.json()["files"]] == [
        ("Test Show - S01E01 - Part 1.1.mkv", "sure", None), ("Test Show - S01E02 - Part 1.2.mkv", "check", "name_taken"),
    ]
    # Nothing was renamed.
    assert first.exists() and second.exists()


async def test_a_folder_of_media_that_is_a_link(authed_client, monkeypatch, tmp_path):
    """The list gives the paths behind it, and the title is still that of the folder inside."""
    real = tmp_path / "volume"
    film = write_file(real / "Test Movie (1984)" / "tm.mkv", "")
    root = single_media_root(monkeypatch, tmp_path)
    root.rmdir()
    link_folder(root, real)
    monkeypatch.setattr(
        "services.media_manager.categories._categories_cache", [{"key": "media", "label": "media", "path": str(root)}],
    )
    [listed] = (await authed_client.get("/api/media/files/media", params={"subpath": "Test Movie (1984)"})).json()["items"]
    assert listed["path"] == str(film.resolve())

    answer = await _ask(authed_client, listed["path"])

    assert answer.json()["files"][0]["name"] == "Test Movie (1984).mkv"


async def test_the_language_is_that_of_the_settings_or_of_the_reader(authed_client, monkeypatch, tmp_path, fake_tmdb):  # noqa: F811
    folder = single_media_root(monkeypatch, tmp_path).resolve()
    path = folder / "Test Show (2005)" / "Season 01" / "show.s01e10.mkv"
    named = []
    for language in ("", "de-DE"):
        answer = await authed_client.post(
            ROUTE, json={"files": [{"path": str(path)}], "naming": {"language": language}}, headers={"x-mk-locale": "en"},
        )
        named.append(answer.json()["files"][0]["name"])
    assert named == ["Test Show - S01E10 - Episode 10.mkv", "Test Show - S01E10 - Folge 10.mkv"]


@pytest.mark.parametrize("path", ["elsewhere/Test.Movie.2019.mkv", ""])
async def test_a_file_out_of_the_folders_of_media_is_refused(authed_client, monkeypatch, tmp_path, path):
    single_media_root(monkeypatch, tmp_path)
    answer = await _ask(authed_client, (tmp_path / path).resolve())
    assert (answer.status_code, answer.json()["detail"]) == (400, "path_not_allowed")


async def test_a_path_that_climbs_out_lists_nothing(authed_client, monkeypatch, tmp_path):
    root = single_media_root(monkeypatch, tmp_path).resolve()
    write_file(tmp_path / "private" / "Test Movie (2019).mkv", "")
    answer = await _ask(authed_client, root / ".." / "private" / "Test.Movie.2019.mkv")
    # Were the folder read, the name would be told as taken.
    assert answer.json()["files"][0]["why"] is None


async def test_what_the_page_cannot_send_is_refused(authed_client):
    assert (await authed_client.post(ROUTE, json={"files": []})).status_code == 422
    assert (await authed_client.post(ROUTE, json={"files": [{"path": "a", "other": 1}]})).status_code == 422


async def test_only_an_administrator_asks_for_names(client):
    assert (await client.post(ROUTE, json={"files": [{"path": "a"}]})).status_code == 401


@pytest.mark.parametrize(("there", "found"), [
    ([], (2005, False)),
    # Of the two shows of this name, the one somebody already has.
    (["series/Test Show (1990)/Season 1/a.mkv"], (1990, True)),
    (["series/Test Show (1990)/Test Show - S01E01.mkv"], (1990, True)),
    # Its very episode is there: this one may be that of the other show, which is new.
    (["series/Test Show (1990)/Season 1/Test Show - S01E02.avi"], (1990, False)),
    (["series/Test Show (1990)/Season 1/Test Show - S01E03.avi"], (1990, True)),
    (["series/Test Show (1990)/Test Show - S01E01.mkv", "series/Test Show (1990)/Test Show - S01E02.mkv"], (1990, False)),
    # Both, a film of that name, a release, or a folder that holds nothing of it: nobody can tell.
    (["series/Test Show (1990)/Season 1/a.mkv", "series/Test Show (2005)/Season 1/a.mkv"], (2005, False)),
    (["films/Test Show (1990)/Test Show (1990).mkv"], (2005, False)),
    (["downloads/Test.Show.1990.COMPLETE-TEAM/Season 1/a.mkv"], (2005, False)),
])
async def test_of_two_shows_of_one_name_the_one_that_is_put_away_is_meant(authed_client, monkeypatch, tmp_path, fake_tmdb, there, found):  # noqa: F811
    fake_tmdb.series[6] = ("Test Show", "Test Show", "1990-01-01", {1: 9})
    root = single_media_root(monkeypatch, tmp_path).resolve()
    places = [{"key": one, "label": one, "path": str(root / one)} for one in ("downloads", "series", "films")]
    monkeypatch.setattr("services.media_manager.categories._categories_cache", places)
    for name in (*there, "downloads/Test.Show.S01E02.mkv"):
        write_file(root / name, "")

    told = (await _ask(authed_client, root / "downloads/Test.Show.S01E02.mkv")).json()

    [title] = told["titles"]
    assert (int(title["found"]["year"]), title["is_sure"]) == found
    assert told["files"][0]["state"] == ("sure" if found[1] else "check")

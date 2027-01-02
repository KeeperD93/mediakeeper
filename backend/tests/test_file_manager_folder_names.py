"""The names proposed for folders: title and year, or the season as those beside it are named."""
import pytest

from tests._names_bench import fake_tmdb  # noqa: F401 -- a fixture
from tests.test_file_manager_home import _fill, media  # noqa: F401

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("fake_tmdb")]
ROUTE = "/api/media/naming/folders"


async def _named(client, media, *folders: str) -> list[tuple]:  # noqa: F811
    answer = await client.post(ROUTE, json={"paths": [str(media / one) for one in folders]}, headers={"x-mk-locale": "fr"})
    assert answer.status_code == 200, answer.text
    return [(one["name"], one["state"], one["why"]) for one in answer.json()]


@pytest.mark.parametrize(("folder", "holds", "named"), [
    ("Test.Show.2005.COMPLETE.1080p-TEAM", "Season 1/a.S01E01.mkv", ("Test Show (2005)", "sure", None)),
    ("test show", "Test Show - S01E01.mkv", ("Test Show (2005)", "sure", None)),
    ("Test Show (2005)", "Season 1/a.mkv", ("Test Show (2005)", "done", None)),
    # What tells the media server the very title stays.
    ("Test.Show [tmdbid-1]", "Season 1/a.mkv", ("Test Show (2005) [tmdbid-1]", "sure", None)),
    ("Test.Movie.2019.MULTi.2160p-TEAM", "a.mkv", ("Test Movie (2019)", "sure", None)),
    # Two films bear this title.
    ("Test Movie", "test.movie.mkv", ("Test Movie (2019)", "check", "title_unsure")),
    ("Unheard Of", "Unheard Of.mkv", (None, "unknown", "title_unknown")),
    ("Animation", "Test Movie (2019)/a.mkv", (None, "unknown", "not_a_title")),
    ("Test.Show.S02.1080p-TEAM", "test.show.s02e01.mkv", (None, "unknown", "one_season")),
])
async def test_the_folder_of_a_title(authed_client, media, folder, holds, named):  # noqa: F811
    _fill(media, f"downloads/{folder}/{holds}")
    assert await _named(authed_client, media, f"downloads/{folder}") == [named]


@pytest.mark.parametrize(("folder", "beside", "named"), [
    ("S03", ["Saison 01", "Saison 02"], ("Saison 03", "sure", None)),
    ("Season 3", ["Saison 01 (MULTI)", "Saison 02 (VOSTFR)", "S04"], ("Saison 03 (MULTI)", "sure", None)),
    ("Saison 03", ["Saison 01", "Saison 02"], ("Saison 03", "done", None)),
    # Alone, it is named in the language of the titles, and keeps its mark.
    ("Season 3 (MULTI)", [], ("Saison 03 (MULTI)", "sure", None)),
    ("Specials", ["Saison 01"], ("Specials", "done", None)),
])
async def test_the_folder_of_a_season(authed_client, media, folder, beside, named):  # noqa: F811
    _fill(media, *(f"series/Test Show/{one}/a.S01E01.mkv" for one in beside), f"series/Test Show/{folder}/Test.Show.S03E01.MULTi.1080p.mkv")
    assert await _named(authed_client, media, f"series/Test Show/{folder}") == [named]


async def test_many_folders_are_answered_in_several_times(authed_client, media, monkeypatch):  # noqa: F811
    monkeypatch.setattr("services.media_names._catalogue._QUESTIONS_MAX", 1)
    _fill(media, "films/Test.Movie.2019/a.mkv", "films/Le.Voyage.2001/b.mkv")
    folders = ("films/Test.Movie.2019", "films/Le.Voyage.2001")
    states = [[state for _, state, _ in await _named(authed_client, media, *folders)] for _ in range(3)]
    assert states[-1] == ["sure", "sure"]


async def test_what_is_no_folder_of_the_media_is_given_no_name(authed_client, media, tmp_path):  # noqa: F811
    _fill(media, "films/a.mkv")
    assert await _named(authed_client, media, "../..", "films", "films/a.mkv", "films/gone") == [(None, "unknown", None)] * 4


async def test_only_an_administrator_asks(client):
    assert (await client.post(ROUTE, json={"paths": ["a"]})).status_code == 401

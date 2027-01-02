"""The names proposed for folders: title and year, or the season as those beside it are named."""
import pytest

from services.file_manager import _folder_names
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


@pytest.mark.parametrize(("folder", "holds", "named"), [
    # Several titles kept together: the first of them names nothing.
    ("4K", ["Test.Movie.2019.mkv", "Le.Voyage.2001.mkv"], (None, "unknown", "several_titles")),
    ("Kids", ["Test.Show.S01E01.mkv", "Other.Show.S01E01.mkv"], (None, "unknown", "several_titles")),
    # Only one for now: it may be the folder of those to watch.
    ("To watch", ["Test.Movie.2019.mkv"], ("Test Movie (2019)", "check", "title_unsure")),
    # One film in two parts, or in two versions.
    ("Test.Movie.2019.DVDRip", ["test.movie-cd1.avi", "test.movie-cd2.avi"], ("Test Movie (2019)", "sure", None)),
    ("Test.Movie.2019", ["Test.Movie.2019.1080p.mkv", "Test.Movie.2019.2160p.mkv"], ("Test Movie (2019)", "sure", None)),
    # Numbered without a word: episodes, perhaps. The film of that name is not what is looked for.
    ("Test Show", ["01.mkv", "02.mkv"], ("Test Show (2005)", "check", "title_unsure")),
])
async def test_what_a_folder_holds_tells_whether_it_is_that_of_a_title(authed_client, media, folder, holds, named):  # noqa: F811
    _fill(media, *(f"downloads/{folder}/{name}" for name in holds))
    assert await _named(authed_client, media, f"downloads/{folder}") == [named]


async def test_a_season_keeps_the_name_it_has_and_gives_it_to_no_other(authed_client, media):  # noqa: F811
    folders = ["Saison 1 - La maison", "Saison 2 - L'asile", "S03", "Season 4 - Le cirque"]
    _fill(media, *(f"series/Test Show/{one}/a.mkv" for one in folders))
    assert await _named(authed_client, media, *(f"series/Test Show/{one}" for one in folders)) == [
        ("Saison 1 - La maison", "done", None), ("Saison 2 - L'asile", "done", None),
        ("Saison 3", "sure", None), ("Saison 4 - Le cirque", "sure", None),
    ]


@pytest.mark.parametrize("folder", ["Trailers", "backdrops", "Deleted Scenes", "BDMV"])
async def test_the_extras_of_a_show_keep_the_name_they_are_known_by(authed_client, media, fake_tmdb, folder):  # noqa: F811
    """One film bears this name on TMDB, and only one: it would be certain."""
    fake_tmdb.films[30] = (folder, folder, "2015-01-01")
    _fill(media, f"series/Test Show/{folder}/{folder}.mkv", "series/Test Show/Season 1/a.mkv")
    assert await _named(authed_client, media, f"series/Test Show/{folder}") == [(None, "unknown", "bonus")]


async def test_a_folder_of_thousands_is_read_once(authed_client, media, monkeypatch):  # noqa: F811
    shows = [f"Show {n}" for n in range(30)]
    _fill(media, *(f"series/{one}/Season {n}/a.mkv" for one in shows for n in (1, 2)))
    read, folders_in = [], _folder_names._folders_in
    monkeypatch.setattr(_folder_names, "_folders_in", lambda folder: read.append(folder) or folders_in(folder))
    await _named(authed_client, media, *(f"series/{one}" for one in shows), *(f"series/Show 1/Season {n}" for n in (1, 2)))
    # Each once, the one that holds them all included.
    assert sorted(folder.name for folder in read) == sorted([*shows, "Season 1", "Season 2", "series"])


@pytest.mark.parametrize(("folder", "beside", "named"), [
    ("S03", ["Saison 01", "Saison 02"], ("Saison 03", "sure", None)),
    ("Season 3", ["Saison 01 (MULTI)", "Saison 02 (VOSTFR)", "S04"], ("Saison 03 (MULTI)", "sure", None)),
    ("Saison 03", ["Saison 01", "Saison 02"], ("Saison 03", "done", None)),
    # Alone, somebody chose its name; that of a release is written in the language of the titles. Its mark is kept.
    ("Season 3 (MULTI)", [], ("Season 3 (MULTI)", "done", None)),
    ("S03 (MULTI)", [], ("Saison 03 (MULTI)", "sure", None)),
    # The mark of its own, where the others have another one, or none.
    ("Saison 03 (VF)", ["Saison 01", "Saison 02"], ("Saison 03 (VF)", "done", None)),
    ("Saison 3 (VOSTFR)", ["Saison 01 (MULTI)", "Saison 02 (MULTI)"], ("Saison 03 (VOSTFR)", "sure", None)),
    ("Saison 03 Partie 2", ["Saison 01", "Saison 02"], ("Saison 03 Partie 2", "done", None)),
    ("Specials", ["Saison 01"], ("Specials", "done", None)),
    ("S03", ["1. Staffel", "2. Staffel"], ("3. Staffel", "sure", None)),
    ("3. Staffel", ["1. Staffel", "2. Staffel"], ("3. Staffel", "done", None)),
    ("3. Staffel", [], ("3. Staffel", "done", None)),
    # A rank is written otherwise for each.
    ("3rd Season (VF) - The House", ["1st Season"], ("3rd Season (VF) - The House", "done", None)),
    ("S03", ["1st Season", "2nd Season"], ("Saison 03", "sure", None)),
    ("Season 3", ["Season 01", *(f"Season {n}" for n in range(10, 15))], ("Season 03", "sure", None)),
    ("S03", ["Season 1", "Season 02", "Season 04", "Season 11"], ("Season 03", "sure", None)),
    ("Season 3 - The House (VF)", ["Season 01"], ("Season 03 - The House (VF)", "sure", None)),
    ("Season 3 1080p WEB-DL", ["Season 1"], ("Season 3", "sure", None)),
    ("S03.MULTI.1080p.WEB-DL.x264-TEAM", ["Season 1"], ("Season 3", "sure", None)),
    ("S03.VOSTFR.1080p.WEB-DL.x264-TEAM", ["Season 1 (VF)"], ("Season 3 (MULTI)", "sure", None)),
    ("S03.Part.Two.1080p.WEB-DL", ["Season 1"], ("Season 3 Part Two", "sure", None)),
])
async def test_the_folder_of_a_season(authed_client, media, folder, beside, named):  # noqa: F811
    _fill(media, *(f"series/Test Show/{one}/a.S01E01.mkv" for one in beside), f"series/Test Show/{folder}/Test.Show.S03E01.MULTi.1080p.mkv")
    assert await _named(authed_client, media, f"series/Test Show/{folder}") == [named]


@pytest.mark.parametrize("beside", [[], ["Saison 04", "Saison 05"]])
async def test_a_season_that_says_more_than_its_number_keeps_its_name(authed_client, media, beside):  # noqa: F811
    """Several seasons in one folder, a version, a count: written shorter, it would say something else."""
    folders = [
        "Saison 1-3", "S01-S03", "Saison 1 & 2", "Season 1-5 Complete", "Saison 1 (version longue)", "Saison 1 (Partie 2)", "Season 1 (US)",
        "Saison 01 - 12 épisodes", "Saison 1 - 24 heures", "Season 1 - Episodes 1-10", "Saison 1 1080p - La maison", "Saison 1.5", "Saison 01bis",
    ]
    for n, folder in enumerate(folders):
        _fill(media, *(f"series/Show {n}/{one}/a.mkv" for one in (folder, *beside)))
    named = await _named(authed_client, media, *(f"series/Show {n}/{folder}" for n, folder in enumerate(folders)))
    assert named == [(folder, "done", None) for folder in folders]


async def test_the_name_of_a_season_of_another_show_is_never_copied(authed_client, media):  # noqa: F811
    """Not that of the first show, but that of most of them, and never what it is called."""
    _fill(
        media, "series/A Show/Saison 1 - La maison/a.mkv", "series/A Show/Saison 2 - L'asile/a.mkv",
        *(f"series/{one} Show/Saison 01/a.mkv" for one in "BCD"), "series/E Show/S03/a.mkv",
    )
    assert await _named(authed_client, media, "series/B Show/Saison 01", "series/E Show/S03") == [
        ("Saison 01", "done", None), ("Saison 03", "sure", None),
    ]


async def test_a_word_of_a_title_is_no_language(authed_client, media):  # noqa: F811
    episodes = ("S06E01.MULTi.1080p", "S06E02.MULTi.1080p", "S06E15.The.French.Mistake.1080p")
    _fill(media, "series/Test Show/Season 1 (MULTI)/a.mkv", *(f"series/Test Show/S06/Test.Show.{one}.mkv" for one in episodes))
    assert await _named(authed_client, media, "series/Test Show/S06") == [("Season 6 (MULTI)", "sure", None)]
    _fill(media, "series/Test Show/Season 7 (MULTI)/Test.Show.S07E15.The.French.Mistake.mkv")
    assert await _named(authed_client, media, "series/Test Show/Season 7 (MULTI)") == [("Season 7 (MULTI)", "done", None)]


async def test_the_only_season_of_a_show_is_named_as_those_of_the_shows_around(authed_client, media):  # noqa: F811
    _fill(media, "series/A Show/Season 1/a.mkv", "series/B Show/S01/a.mkv", "series/C Show/Season 1/a.mkv")
    assert await _named(authed_client, media, *(f"series/{one}" for one in ("B Show/S01", "C Show/Season 1"))) == [
        ("Season 1", "sure", None), ("Season 1", "done", None),
    ]


async def test_two_folders_are_never_given_one_name_without_a_word(authed_client, media):  # noqa: F811
    _fill(media, *(f"films/{one}/Test.Movie.2019.mkv" for one in ("Test.Movie.2019.1080p", "Test.Movie.2019.2160p")))
    asked = [f"films/Test.Movie.2019.{one}" for one in ("1080p", "2160p")]
    assert await _named(authed_client, media, *asked) == [("Test Movie (2019)", "check", "same_name")] * 2
    _fill(media, "films/Test Movie (2019)/Test Movie (2019).mkv")
    assert await _named(authed_client, media, asked[0]) == [("Test Movie (2019)", "check", "name_taken")]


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

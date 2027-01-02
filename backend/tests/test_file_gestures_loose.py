"""The subtitles that do not bear the name of their video: they follow it, and come back with it."""
import pytest

from services.file_gestures import _loose
from services.file_gestures._wanted import Wanted
from tests._gestures_bench import rename, run, tree, write
from tests.test_file_gestures_routes import _ask, _lines, _undo, media  # noqa: F401

pytestmark = pytest.mark.asyncio
FILM = "Test.Movie.2020.1080p.mkv"
EPISODES = [f"Show.S01E0{n}.1080p.WEB.mkv" for n in (1, 2)]


@pytest.fixture
def lot(media):  # noqa: F811
    """The folder a download came in."""
    (media / "Films").mkdir()
    return media / "Downloads" / "Lot"


async def _put_away(client, lot, videos: dict[str, str]) -> tuple[dict, list[dict]]:
    told = await _ask(client, "move", *(
        {"path": str(write(lot / name)), "folder": str(lot.parents[1] / "Films"), "name": new} for name, new in videos.items()
    ))
    return told, await _lines(client, told)


@pytest.mark.parametrize(("beside", "arrived"), [
    # In a folder of their own, by their language, with what they say of it.
    (["Subs/2_French.srt", "Subs/3_English.srt"], [".en.srt", ".fr.srt"]),
    (["Subtitles/French.srt", "Subtitles/French (Forced).srt", "Subtitles/English[SDH].ass"], [".en.sdh.ass", ".fr.forced.srt", ".fr.srt"]),
    (["Subs/2_French.idx", "Subs/2_French.sub"], [".fr.idx", ".fr.sub"]),
    # Two of one language, and one nobody knows.
    (["Subs/2_French.srt", "Subs/3_French.srt"], [".fr.2.srt", ".fr.srt"]),
    (["Subs/Latin American.srt"], [".Latin American.srt"]),
    (["Subs/Test.Movie.2020.1080p/2_French.srt"], [".fr.srt"]),
    # Beside it: a part of its name, the language alone, or before the name.
    (["Test.Movie.2020.srt"], [".srt"]),
    (["Test.Movie.fr.srt"], [".fr.srt"]),
    (["French.srt"], [".fr.srt"]),
    (["fr_Test.Movie.2020.1080p.srt"], [".fr.srt"]),
    # The one that bears its name keeps the plain one.
    (["Test.Movie.2020.1080p.fr.srt", "Subs/2_French.srt"], [".fr.2.srt", ".fr.srt"]),
])
async def test_they_follow_their_film_and_come_back(authed_client, media, lot, beside, arrived):  # noqa: F811
    for name in beside:
        write(lot / name, f"text of {name}")
    write(lot / FILM)
    before = tree(media)
    told, [line] = await _put_away(authed_client, lot, {FILM: "Film (2020).mkv"})
    assert sorted(name.removeprefix("Films/Film (2020)") for name in tree(media)) == sorted([".mkv", *arrived])
    assert (line["beside"], line["left"]) == (len(beside), [])
    assert (await _undo(authed_client, told)).json()["status"] == "done"
    assert tree(media) == before


@pytest.mark.parametrize("beside", [
    ["Show.S01E01.FR.srt", "Show.S01E02.FR.srt"],
    ["Subs/Show.S01E01.1080p.WEB/2_French.srt", "Subs/Show.S01E02.1080p.WEB/2_French.srt"],
    ["Subs/Show.S01E01.1080p.WEB.fr.srt", "Subs/Show.1x02.French.srt"],
])
async def test_each_episode_has_its_own(authed_client, media, lot, beside):  # noqa: F811
    for n, name in enumerate(beside, start=1):
        write(lot / name, f"episode {n}")
    await _put_away(authed_client, lot, {name: f"Show - S01E0{n}.mkv" for n, name in enumerate(EPISODES, start=1)})
    assert {name: text for name, text in tree(media).items() if name.endswith(".srt")} == {
        f"Films/Show - S01E0{n}.fr.srt": f"episode {n}" for n in (1, 2)
    }


@pytest.mark.parametrize(("there", "stays"), [
    # Of another film, of another episode, or of nobody that can be told.
    ([FILM, "Other.Movie.fr.srt"], "Other.Movie.fr.srt"),
    ([FILM, "Test.Movie.2.2021.1080p.mkv", "French.srt"], "French.srt"),
    (["Test.Movie.2.2021.1080p.mkv", "Test.Movie.fr.srt"], "Test.Movie.fr.srt"),
    (["Show.S01E01.1080p.mkv", "Show.S01E02.fr.srt"], "Show.S01E02.fr.srt"),
    (["Show.S01E01.1080p.mkv", "Show.S02E01.fr.srt"], "Show.S02E01.fr.srt"),
    ([FILM, "Test.Movie.2020.720p.mkv", "Test.Movie.2020.fr.srt"], "Test.Movie.2020.fr.srt"),
    (["Film.FRENCH.mkv", "Other.FRENCH.mkv", "French.srt"], "French.srt"),
    ([FILM, "Extras/French.srt"], "Extras/French.srt"),
    ([FILM, "Notes.txt"], "Notes.txt"),
])
async def test_what_may_be_of_another_stays(authed_client, media, lot, there, stays):  # noqa: F811
    for name in there:
        write(lot / name)
    await _put_away(authed_client, lot, {there[0]: "New.mkv"})
    assert f"Downloads/Lot/{stays}" in tree(media)


async def test_where_files_of_all_kinds_arrive_a_language_says_nothing(media):  # noqa: F811
    for name in ("Movie.2020.mkv", "French.srt", "Movie.fr.srt"):
        write(media / name)
    await run([Wanted(str(media / "Movie.2020.mkv"), folder=str(media / "Films"), name="Film.mkv")])
    assert tree(media).keys() == {"Films/Film.mkv", "Films/Film.fr.srt", "French.srt"}


async def test_renamed_where_it_is_a_film_leaves_its_folder_of_subtitles_alone(media):  # noqa: F811
    lot = media / "Lot"
    for name in (FILM, "Subs/2_French.srt", "English.srt"):
        write(lot / name)
    await run(rename(lot, (FILM, "Film (2020).mkv")))
    assert tree(lot).keys() == {"Film (2020).mkv", "Film (2020).en.srt", "Subs/2_French.srt"}


async def test_a_folder_that_cannot_be_read_stops_nothing(media, monkeypatch):  # noqa: F811
    def refuse(_):
        raise PermissionError("closed")
    monkeypatch.setattr(_loose, "_subtitles_in", refuse)
    write(media / "Lot" / FILM)
    await run(rename(media / "Lot", (FILM, "Film.mkv")))
    assert tree(media).keys() == {"Lot/Film.mkv"}


async def test_the_trash_takes_nothing_that_is_not_surely_its_own(authed_client, media, lot):  # noqa: F811
    for name in (FILM, "French.srt", "Subs/2_French.srt"):
        write(lot / name)
    await _ask(authed_client, "trash", {"path": str(lot / FILM)})
    assert {"Downloads/Lot/French.srt", "Downloads/Lot/Subs/2_French.srt"} <= tree(media).keys()

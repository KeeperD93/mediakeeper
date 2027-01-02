"""The subtitles that do not bear the name of their video: they follow it, and come back with it."""
import pytest

from constants.file_gestures import DONE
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
    # Told by the folder it is in, by a region, and as the track of a comment.
    (["Subs/French/Test.Movie.srt", "Subs/English/Test.Movie.srt"], [".en.srt", ".fr.srt"]),
    (["Subs/French (Canadian).srt", "Subs/French.srt"], [".fr.2.srt", ".fr.srt"]),
    (["Subs/2_English (Commentary).srt", "Subs/3_English.srt"], [".en.commentary.srt", ".en.srt"]),
    # The rank after the code, and a language that is also a word of the title.
    (["Subs/fr_1.srt", "Subs/fr_2.srt", "Subs/eng_3.srt"], [".en.srt", ".fr.2.srt", ".fr.srt"]),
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


@pytest.mark.parametrize(("video", "subtitle", "end"), [
    # A word of the title is no language, were it one elsewhere.
    ("It.2017.1080p.mkv", "It.fr.srt", ".fr.srt"), ("It.2017.1080p.mkv", "It.srt", ".srt"), ("No.2012.1080p.mkv", "No.fr.srt", ".fr.srt"),
    ("Là-haut.2009.1080p.mkv", "Subs/La-haut.fr.srt", ".fr.srt"), ("Mourir.Un.Jour.2021.mkv", "Subs/No.Time.to.Try.2021.fr.srt", ".fr.srt"),
    ("The.Italian.Test.2003.mkv", "The.Italian.Test.2003.en.srt", ".en.srt"), ("Le.Test.italien.2003.mkv", "Subs/The.Italian.Test.2003.en.srt", ".en.srt"),
    ("The.French.Test.2021.mkv", "French.srt", ".fr.srt"), ("The.English.Test.1996.mkv", "Subs/2_English.srt", ".en.srt"),
    # Of another country, and dated a year apart.
    (FILM, "Subs/Test.Movie.2019.fr.srt", ".fr.srt"), (FILM, "Test.Movie.VI.srt", ".vi.srt"),
    ("Le.Test.italien.2003.mkv", "Subs/The.Italian.Test.en.srt", ".en.srt"), (FILM, "Test.Movie.pt-BR.srt", ".pt.srt"),
    # After the whole name of the video, whatever it ends with.
    ("Test.Movie.2020.FR.mkv", "Subs/Test.Movie.2020.FR.en.srt", ".en.srt"), ("Test.Movie.2020.VO.mkv", "Subs/Test.Movie.2020.VO.fr.srt", ".fr.srt"),
    # As platforms write them, and with a number that is not that of a sequel.
    (FILM, "Subs/Test.Movie.2020.1080p.es-419.srt", ".es.srt"), (FILM, "Subs/Test.Movie.2020.1080p.zh-Hans.srt", ".zh.srt"),
    (FILM, "es-419.srt", ".es.srt"), (FILM, "Subs/2_Test.Movie.fr.srt", ".fr.srt"), (FILM, "Subs/Test.Movie.DTS.5.1.fr.srt", ".fr.srt"),
    # But one of the release is.
    ("Test.Movie.2020.FRENCH.1080p.mkv", "Test.Movie.2020.French.srt", ".fr.srt"),
])
async def test_the_language_is_not_read_in_the_title(authed_client, media, lot, video, subtitle, end):  # noqa: F811
    write(lot / subtitle)
    await _put_away(authed_client, lot, {video: "New.mkv"})
    assert tree(media).keys() == {"Films/New.mkv", f"Films/New{end}"}


@pytest.mark.parametrize(("theirs", "others"), [
    ("Subs/Show.S01E02.fr.srt", ["Subs/Show.S01E01.fr.srt", "Subs/Show.S01E03.fr.srt"]),
    ("Subs/Show.S01E02.1080p.WEB/2_French.srt", ["Subs/Show.S01E01.1080p.WEB/2_French.srt"]),
    ("Subs/02.fr.srt", ["Subs/01.fr.srt", "Subs/03.fr.srt"]), ("02.srt", ["01.srt", "03.srt"]), ("Subs/102.srt", ["Subs/101.srt", "Subs/103.srt"]),
])
async def test_the_last_episode_of_a_season_takes_its_own_alone(authed_client, media, lot, theirs, others):  # noqa: F811
    """The rest of the season has left, its subtitles have not."""
    for name in (theirs, *others):
        write(lot / name, name)
    await _put_away(authed_client, lot, {EPISODES[1]: "Show - S01E02.mkv"})
    told = tree(media)
    assert [text for name, text in told.items() if name.startswith("Films/") and not name.endswith(".mkv")] == [theirs]
    assert {f"Downloads/Lot/{name}" for name in others} <= told.keys()


async def test_the_number_of_a_track_is_not_that_of_an_episode(authed_client, media, lot):  # noqa: F811
    """A folder for each episode, its tracks numbered from 2: all of them follow, the second and the third episodes too."""
    episodes = [f"Show.S01E0{n}.1080p.WEB" for n in range(1, 5)]
    for episode in episodes:
        for track in ("2_English", "3_English", "4_French"):
            write(lot / "Subs" / episode / f"{track}.srt")
    await _put_away(authed_client, lot, {f"{episode}.mkv": f"{n}.mkv" for n, episode in enumerate(episodes)})
    assert [name for name in tree(media) if name.startswith("Downloads")] == []


async def test_two_that_wait_aside_do_not_take_one_name(media):  # noqa: F811
    """An exchange goes through other names for a while: each subtitle has its own."""
    lot = media / "Lot"
    for n in (1, 2):
        for name in (f"Show.S01E0{n}.1080p.mkv", f"Show.S01E0{n}.FR.srt", f"Show.S01E0{n}.EN.srt"):
            write(lot / name)
    lines = await run(rename(lot, ("Show.S01E01.1080p.mkv", "Show.S01E02.1080p.mkv"), ("Show.S01E02.1080p.mkv", "Show.S01E01.1080p.mkv")))
    assert {line.result for line in lines.values()} == {DONE}
    assert tree(lot)["Show.S01E01.1080p.fr.srt"] == "Show.S01E02.FR.srt"


async def test_a_subtitle_that_bears_the_name_of_another_film_is_not_looked_at(media, monkeypatch):  # noqa: F811
    """In a folder of thousands of films, each with its own: renaming one of them waited a minute for it."""
    for n in range(20):
        write(media / "Films" / f"Film {n} (1999).mkv")
        write(media / "Films" / f"Film {n} (1999).fr.srt")
    looked = []
    owner_of = _loose._owner_of
    monkeypatch.setattr(_loose, "_owner_of", lambda one, *more, **options: looked.append(one.path.name) or owner_of(one, *more, **options))
    write(media / "Films" / "Film 3.fr.srt")
    await run(rename(media / "Films", ("Film 2 (1999).mkv", "New.mkv")))
    assert looked == ["Film 3.fr.srt"]
    assert "New.fr.srt" in {name.removeprefix("Films/") for name in tree(media)}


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
    ([FILM, "Subs/Other.Movie.2019.fr.srt"], "Subs/Other.Movie.2019.fr.srt"),
    ([FILM, "Subs/Other.Movie.fr.srt", "Subs/Test.Movie.fr.srt"], "Subs/Other.Movie.fr.srt"),
    ([FILM, "Subs/Test.Movie.2.fr.srt"], "Subs/Test.Movie.2.fr.srt"),
    ([FILM, "Test.Movie.VI.fr.srt"], "Test.Movie.VI.fr.srt"),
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


async def test_a_subtitle_whose_name_would_be_too_long_does_not_keep_its_video(authed_client, media, lot):  # noqa: F811
    name = "a" * 245
    write(lot / "Subs" / "Traditional words of nobody knows which language.srt")
    await _put_away(authed_client, lot, {FILM: f"{name}.mkv"})
    assert f"Films/{name}.mkv" in tree(media)
    assert "Downloads/Lot/Subs/Traditional words of nobody knows which language.srt" in tree(media)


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

"""Files renamed and moved by a gesture: each ends where it was meant to, whole, and nothing is ever replaced unasked."""
import errno
import os
from dataclasses import replace
from pathlib import Path

import pytest

from constants.file_gestures import (
    DESTINATION_EXISTS,
    DONE,
    FILE_REPLACED,
    INTO_ITSELF,
    MOVE_FAILED,
    PATH_NOT_ALLOWED,
    PLACE_NOT_FREED,
    SAME,
    SAME_FILE,
    SOURCE_NOT_FOUND,
    VOLUME_AWAY,
)
from services import media_manager
from services.file_gestures import _work
from services.file_gestures._line import Mark, mark_of, seen_at
from services.file_gestures._plan import plan_moves
from services.file_gestures._wanted import Wanted
from tests._gestures_bench import back, rename, results, run, tree, write
from tests._media_helpers import link_folder, needs_symlinks, single_media_root

pytestmark = pytest.mark.asyncio


@pytest.fixture
def media(monkeypatch, tmp_path) -> Path:
    return single_media_root(monkeypatch, tmp_path).resolve()


def _season(folder: Path, *numbers: int, subtitles: bool = True) -> None:
    for n in numbers:
        write(folder / f"E{n}.mkv")
        if subtitles:
            write(folder / f"E{n}.fr.srt")


def _shifted(numbers, by: int) -> list[tuple[str, str]]:
    return [(f"E{n}.mkv", f"E{n + by}.mkv") for n in numbers]


async def test_what_goes_with_a_video_follows_it(media):
    for name in ("Movie.mkv", "Movie.fr.srt", "Movie.en.forced.srt", "Movie.nfo", "Movie-poster.jpg", "Movie.sup", "Movie 2.mkv", "Movie 2.fr.srt"):
        write(media / name)

    lines = await run(rename(media, ("Movie.mkv", "Film (2019).mkv")))

    assert tree(media) == {
        "Film (2019).mkv": "Movie.mkv", "Film (2019).fr.srt": "Movie.fr.srt", "Film (2019).en.forced.srt": "Movie.en.forced.srt",
        "Film (2019).nfo": "Movie.nfo", "Film (2019)-poster.jpg": "Movie-poster.jpg",
        "Movie.sup": "Movie.sup", "Movie 2.mkv": "Movie 2.mkv", "Movie 2.fr.srt": "Movie 2.fr.srt",
    }
    # What nobody can tell stays, and is told.
    assert lines["Movie.mkv"].left == ["Movie.sup"]


async def test_what_two_versions_have_in_common_leaves_only_with_both(media):
    for name in ("Movie.avi", "Movie.mkv", "Movie.fr.srt"):
        write(media / name)

    lines = await run(rename(media, ("Movie.avi", "Old.avi")))
    assert (tree(media).keys(), lines["Movie.avi"].left) == ({"Old.avi", "Movie.mkv", "Movie.fr.srt"}, ["Movie.fr.srt"])

    (media / "Old.avi").rename(media / "Movie.avi")
    await run([Wanted(str(media / name), folder=str(media / "Films")) for name in ("Movie.avi", "Movie.mkv")])
    assert tree(media).keys() == {"Films/Movie.avi", "Films/Movie.mkv", "Films/Movie.fr.srt"}


async def test_what_two_versions_have_in_common_stays_when_they_part(media):
    for name in ("Movie.avi", "Movie.mkv", "Movie.fr.srt"):
        write(media / name)
    await run(rename(media, ("Movie.avi", "Old.avi"), ("Movie.mkv", "New.mkv")))
    assert tree(media).keys() == {"Old.avi", "New.mkv", "Movie.fr.srt"}


async def test_two_files_asked_to_bear_one_name(media):
    for name in ("a.mkv", "b.mkv"):
        write(media / name)
    lines = await run(rename(media, ("a.mkv", "c.mkv"), ("b.mkv", "C.mkv")))
    assert results(lines) == {"a.mkv": DONE, "b.mkv": DESTINATION_EXISTS}
    assert tree(media).keys() == {"c.mkv", "b.mkv"}
    # Refused before anything moved, and not when its turn came.
    assert lines["b.mkv"].blocker == "C.mkv"


async def test_a_file_asked_for_twice_is_done_once(media):
    write(media / "a.mkv")
    lines, _ = plan_moves(rename(media, ("a.mkv", "b.mkv"), ("a.mkv", "c.mkv")))
    assert [line.result for line in lines] == [None, SAME]


async def test_a_folder_that_holds_a_place_of_the_media_does_not_move(media, monkeypatch):
    write(media / "Series" / "E1.mkv")
    monkeypatch.setattr(media_manager.categories, "_categories_cache", [
        {"key": key, "label": key, "path": str(path)} for key, path in (("all", media), ("series", media / "Series"))
    ])
    [line] = (await run([Wanted(str(media / "Series"), name="Shows")])).values()
    assert line.result == PATH_NOT_ALLOWED


async def test_a_subtitle_written_over_since_is_not_taken_back(media):
    """Another one, made for the new name: it is not what went with the video."""
    write(media / "a.mkv")
    write(media / "a.fr.srt")
    [line] = (await run(rename(media, ("a.mkv", "b.mkv")))).values()
    write(media / "b.fr.srt", "a better one, downloaded since")
    await run([back(line)])
    assert tree(media).keys() == {"a.mkv", "b.fr.srt"}


@pytest.mark.parametrize("by", [-1, 1])
async def test_a_whole_season_is_shifted(media, by):
    _season(media, 2, 3, 4, 5, 6)
    lines = await run(rename(media, *_shifted(range(2, 7), by)))
    assert set(results(lines).values()) == {DONE}
    assert tree(media) == {
        f"E{n + by}{end}": f"E{n}{end}" for n in range(2, 7) for end in (".mkv", ".fr.srt")
    }


async def test_a_subtitle_left_alone_stops_the_shift_rather_than_mixing_it(media):
    """That of an episode deleted long ago: each of the next ones would take the subtitle of its neighbour."""
    _season(media, 2, 3, 4)
    write(media / "E1.fr.srt", "of an episode that is gone")
    before = tree(media)

    lines = await run(rename(media, *_shifted((2, 3, 4), -1)))

    assert results(lines) == dict.fromkeys(("E2.mkv", "E3.mkv", "E4.mkv"), DESTINATION_EXISTS)
    assert lines["E2.mkv"].blocker == "E1.fr.srt"
    assert tree(media) == before


@pytest.mark.parametrize("names", [
    [("E1.mkv", "E2.mkv"), ("E2.mkv", "E1.mkv")],
    [("E1.mkv", "E2.mkv"), ("E2.mkv", "E3.mkv"), ("E3.mkv", "E1.mkv"), ("E4.mkv", "E5.mkv")],
    [("E1.mkv", "E2.mkv"), ("E2.mkv", "E1.mkv"), ("E3.mkv", "E4.mkv"), ("E4.mkv", "E3.mkv")],
])
async def test_files_that_exchange_their_names(media, names):
    _season(media, 1, 2, 3, 4)
    moved = {old.removesuffix(".mkv"): new.removesuffix(".mkv") for old, new in names}

    lines = await run(rename(media, *names))

    assert set(results(lines).values()) == {DONE}
    assert tree(media) == {
        f"{moved.get(f'E{n}', f'E{n}')}{end}": f"E{n}{end}" for n in range(1, 5) for end in (".mkv", ".fr.srt")
    }
    # And back again, all at once.
    await run([back(line) for line in lines.values()])
    assert tree(media) == {f"E{n}{end}": f"E{n}{end}" for n in range(1, 5) for end in (".mkv", ".fr.srt")}


async def test_capitals_alone_are_changed_on_every_disk(media):
    write(media / "the film.mkv")
    write(media / "the film.fr.srt")
    write(media / "a folder" / "x.mkv")
    lines = await run(rename(media, ("the film.mkv", "The Film.mkv"), ("a folder", "A Folder")))
    assert set(results(lines).values()) == {DONE}
    assert sorted(os.listdir(media)) == ["A Folder", "The Film.fr.srt", "The Film.mkv"]


async def test_a_line_that_fails_stops_those_that_waited_for_its_place_and_no_other(media, monkeypatch):
    _season(media, 1, 2, 3, 8)
    (media / "E9.mkv").unlink(missing_ok=True)

    def another_file_lands(i, step):
        # Just before the first one, whose place seemed free.
        if i == 0:
            write(media / "E0.mkv", "landed")

    lines = await run(rename(media, *_shifted((1, 2, 3), -1), ("E8.mkv", "E7.mkv")), before=another_file_lands)

    assert results(lines) == {"E1.mkv": DESTINATION_EXISTS, "E2.mkv": PLACE_NOT_FREED, "E3.mkv": PLACE_NOT_FREED, "E8.mkv": DONE}
    held = tree(media)
    assert (held["E0.mkv"], held["E1.mkv"], held["E1.fr.srt"]) == ("landed", "E1.mkv", "E1.fr.srt")


@pytest.mark.parametrize(("change", "code"), [
    (lambda path: write(path, "written over"), FILE_REPLACED), (Path.unlink, SOURCE_NOT_FOUND),
])
async def test_a_file_that_changes_once_the_gesture_has_begun_is_left_alone(media, change, code):
    write(media / "a.mkv")
    write(media / "a.fr.srt")
    lines = await run(rename(media, ("a.mkv", "b.mkv")), before=lambda *_: change(media / "a.mkv") and None)
    assert results(lines) == {"a.mkv": code}
    assert "a.fr.srt" in tree(media)


async def test_a_move_that_fails_leaves_no_folder_behind(media, monkeypatch):
    write(media / "a.mkv")
    write(media / "a.fr.srt")
    real = _work._sync_move

    def full(src, target, **kwargs):
        if src.name == "a.mkv":
            raise OSError(errno.ENOSPC, "No space left on device")
        real(src, target, **kwargs)

    monkeypatch.setattr(_work, "_sync_move", full)
    lines = await run([Wanted(str(media / "a.mkv"), folder=str(media / "Show" / "Season 01"))])
    assert results(lines) == {"a.mkv": MOVE_FAILED}
    assert sorted(os.listdir(media)) == ["a.fr.srt", "a.mkv"]


async def test_files_leave_their_folder_before_it_moves(media):
    write(media / "Show" / "E1.mkv")
    write(media / "Show" / "E2.mkv")
    lines = await run([
        Wanted(str(media / "Show"), folder=str(media / "Series")), Wanted(str(media / "Show" / "E1.mkv"), folder=str(media)),
    ])
    assert set(results(lines).values()) == {DONE}
    assert tree(media).keys() == {"E1.mkv", "Series/Show/E2.mkv"}


async def test_folders_are_made_for_a_file_and_go_when_it_comes_back(media):
    write(media / "E1.mkv")
    lines = await run([Wanted(str(media / "E1.mkv"), folder=str(media / "Show" / "Season 01"), name="Show - S01E01.mkv")])
    assert tree(media).keys() == {"Show/Season 01/Show - S01E01.mkv"}
    line = lines["E1.mkv"]
    assert line.made == [media / "Show", media / "Show" / "Season 01"]
    await run([back(line)])
    assert tree(media) == {"E1.mkv": "E1.mkv"}


async def test_a_name_comes_back_to_the_letter(media):
    """Commas and double spaces, which a new name would lose."""
    write(media / "Hello, you  (2019).mkv")
    write(media / "Hello, you  (2019).fr.srt")
    before = tree(media)
    lines = await run(rename(media, ("Hello, you  (2019).mkv", "Hello you (2019).mkv")))
    await run([back(line) for line in lines.values()])
    assert tree(media) == before


async def test_nothing_is_put_back_on_a_disk_that_is_away(media, monkeypatch):
    """Its mount point is an empty folder: what went there would be hidden once the disk is back."""
    disk = media / "Disk2"
    write(disk / "Movie.mkv")
    [line] = (await run([Wanted(str(disk / "Movie.mkv"), folder=str(media / "Films"))])).values()
    line.around = line.around[:1]  # as if the disk were mounted there
    disk.rmdir()
    write(media / "x", "takes the number of the folder that went")
    disk.mkdir()

    [undone] = (await run([back(line)])).values()

    assert undone.result == VOLUME_AWAY
    assert "Films/Movie.mkv" in tree(media)


@pytest.mark.parametrize(("make", "code"), [
    (lambda m: Wanted(str(m / "gone.mkv"), name="x.mkv"), SOURCE_NOT_FOUND),
    (lambda m: Wanted(str(m.parent / "private.mkv"), name="x.mkv"), PATH_NOT_ALLOWED),
    (lambda m: Wanted(str(m / "a.mkv"), folder=str(m.parent)), PATH_NOT_ALLOWED),
    (lambda m: Wanted(str(m), name="x"), PATH_NOT_ALLOWED),
    (lambda m: Wanted(str(m / "a.mkv"), name="../x.mkv"), "name_not_allowed"),
    (lambda m: Wanted(str(m / "a.mkv"), name="???"), "empty_name"),
    (lambda m: Wanted(str(m / "a.mkv"), name="a.mkv"), SAME),
    (lambda m: Wanted(str(m / "a.mkv"), name="x.mkv", seen=Mark(1, 1)), FILE_REPLACED),
    (lambda m: Wanted(str(m / "a.mkv"), folder=str(m / "b.mkv")), "destination_not_a_directory"),
    (lambda m: Wanted(str(m / "Show"), folder=str(m / "Show" / "Season")), INTO_ITSELF),
    (lambda m: Wanted(str(m / "a.mkv"), name="B.mkv"), DESTINATION_EXISTS),
    (lambda m: Wanted(str(m / "a.mkv"), name="x" * 250 + ".mkv"), "name_too_long"),
])
async def test_what_cannot_be_done_is_refused_and_nothing_moves(media, make, code):
    for name in ("a.mkv", "a.fr.forced.srt", "b.mkv", "Show/E1.mkv"):
        write(media / name)
    write(media / "B.mkv", "b.mkv")
    write(media.parent / "private.mkv")
    before = tree(media)
    [line] = (await run([make(media)])).values()
    assert line.result == code
    assert tree(media) == before


async def test_a_link_moves_alone(media):
    write(media / "All" / "Show" / "E1.mkv")
    link_folder(media / "Mine", media / "All" / "Show")
    await run([Wanted(str(media / "Mine"), name="Yours")])
    assert (media / "Yours" / "E1.mkv").exists()
    assert (media / "All" / "Show" / "E1.mkv").exists()
    assert not (media / "Mine").exists()


async def test_what_is_deleted_goes_with_what_goes_with_it(media):
    for name in ("Movie.mkv", "Movie.fr.srt", "Movie 2.mkv", "Movie 2.fr.srt", "Old/a.mkv"):
        write(media / name)
    lines = await run([Wanted(str(media / "Movie.mkv")), Wanted(str(media / "Old"))], delete=True)
    assert set(results(lines).values()) == {DONE}
    assert tree(media).keys() == {"Movie 2.mkv", "Movie 2.fr.srt"}


async def test_a_video_is_only_deleted_when_it_is_asked_for_itself(media):
    """Said to be a subtitle or a picture that goes with it, another film would go without a word."""
    others = ["crime-scene.fr.srt", "crime-scene.mkv", "crime-trailer.mkv"]
    for name in ("crime.mkv", "crime.fr.srt", *others):
        write(media / name)
    lines = await run([Wanted(str(media / "crime.mkv"))], delete=True)
    assert (sorted(tree(media)), sorted(lines["crime.mkv"].left)) == (others, others)


async def test_two_files_that_only_differ_by_their_capitals_are_two_files(media):
    write(media / "Movie.mkv")
    if (media / "movie.mkv").exists():
        pytest.skip("this disk takes them for one")
    write(media / "movie.mkv")
    # Sent to two places, both come back.
    moved = await run([Wanted(str(media / name), name=f"{n}.mkv") for n, name in enumerate(("Movie.mkv", "movie.mkv"))])
    assert set(results(moved).values()) == {DONE}
    assert set(results(await run([back(line) for line in moved.values()])).values()) == {DONE}
    assert tree(media) == {"Movie.mkv": "Movie.mkv", "movie.mkv": "movie.mkv"}
    lines = await run([Wanted(str(media / name)) for name in ("Movie.mkv", "movie.mkv")], delete=True)
    assert (set(results(lines).values()), tree(media)) == ({DONE}, {})


@needs_symlinks
async def test_a_library_of_links_is_put_in_order_like_any_other(media):
    """A list tells the size of the file a link leads to, not that of the link."""
    real = write(media / "store/real.mkv", "a whole film")
    (media / "films").mkdir()
    (media / "a.mkv").symlink_to(real)
    other = media / "films/Movie.mkv"
    other.symlink_to(write(media / "store/other.mkv", "another"))
    wanted = Wanted(str(media / "a.mkv"), folder=str(media / "films"), name="Movie.mkv", seen=seen_at(media / "a.mkv"))
    refused = (await run([wanted]))["a.mkv"]
    assert refused.result == DESTINATION_EXISTS
    assert results(await run([replace(wanted, replaces=seen_at(other))])) == {"a.mkv": DONE}
    assert (other.is_symlink(), other.read_text(), real.read_text()) == (True, "a whole film", "a whole film")
    assert (media / "store/other.mkv").read_text() == "another"


async def test_deleting_the_old_version_keeps_the_subtitles_of_the_new_one(media):
    for name in ("Movie.avi", "Movie.mkv", "Movie.fr.srt"):
        write(media / name)
    lines = await run([Wanted(str(media / "Movie.avi"))], delete=True)
    assert (tree(media).keys(), lines["Movie.avi"].left) == ({"Movie.mkv", "Movie.fr.srt"}, ["Movie.fr.srt"])


async def test_a_file_asked_for_along_with_its_video_goes_where_its_own_line_says(media):
    """In two lines, it would be told as moved by both."""
    for name in ("a.mkv", "a.fr.srt", "a.nfo"):
        write(media / name)
    (media / "away").mkdir()
    lines = await run([*rename(media, ("a.mkv", "b.mkv")), Wanted(str(media / "a.nfo"), str(media / "away"))])
    assert results(lines) == {"a.mkv": DONE, "a.nfo": DONE}
    assert [len(line.files) for line in lines.values()] == [2, 1]
    assert tree(media).keys() == {"b.mkv", "b.fr.srt", "away/a.nfo"}


async def test_what_two_versions_have_in_common_goes_where_its_own_line_says(media):
    for name in ("Movie.avi", "Movie.mkv", "Movie.fr.srt"):
        write(media / name)
    (media / "Films").mkdir()
    lines = await run([
        *(Wanted(str(media / name), str(media / "Films")) for name in ("Movie.avi", "Movie.mkv")),
        Wanted(str(media / "Movie.fr.srt"), name="Other.srt"),
    ])
    assert set(results(lines).values()) == {DONE}
    assert tree(media).keys() == {"Films/Movie.avi", "Films/Movie.mkv", "Other.srt"}


async def test_a_name_that_is_on_a_disk_is_kept_to_the_letter(media):
    """Linux takes signs that Windows refuses: such a file is replaced, or kept beside, under its very name."""
    if os.name == "nt":
        pytest.skip("this disk has no such name")
    old = write(media / "Who: is it?.mkv", "old")
    write(media / "new/Who: is it?.mkv", "new")
    source = str(media / "new/Who: is it?.mkv")
    await run([Wanted(source, folder=str(media), name="Who: is it? (2).mkv")])
    assert "Who: is it? (2).mkv" in tree(media)
    write(media / "new/Who: is it?.mkv", "newer")
    await run([Wanted(source, folder=str(media), name=old.name, replaces=mark_of(old))])
    assert tree(media)["Who: is it?.mkv"] == "newer"


@pytest.mark.parametrize("replaces", [True, False])
async def test_one_file_under_two_names_is_left_alone(media, replaces):
    """A download kept beside its copy by a hard link: to put one in place of the other would do nothing, or worse."""
    kept = write(media / "films/Movie.mkv")
    write(media / "films/Movie.fr.srt")
    (media / "downloads").mkdir()
    os.link(kept, media / "downloads/Movie.mkv")
    before = tree(media)
    wanted = Wanted(str(media / "downloads/Movie.mkv"), folder=str(media / "films"), replaces=mark_of(kept) if replaces else None)
    assert results(await run([wanted])) == {"Movie.mkv": SAME_FILE}
    assert tree(media) == before


async def test_what_was_written_again_since_is_told_when_its_video_goes_back(media):
    write(media / "Movie.mkv")
    write(media / "Movie.nfo")
    [line] = (await run(rename(media, ("Movie.mkv", "Film.mkv")))).values()
    write(media / "Film.nfo", "written again by the media server")
    [undone] = (await run([back(line)])).values()
    assert (undone.result, undone.left) == (DONE, ["Film.nfo"])
    assert tree(media).keys() == {"Movie.mkv", "Film.nfo"}

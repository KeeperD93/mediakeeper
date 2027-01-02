"""A file put in place of another one: only those that were shown and agreed to go, each still as it was seen."""
from dataclasses import replace
from pathlib import Path

import pytest

from constants.file_gestures import DESTINATION_EXISTS, DONE, TARGET_CHANGED
from services.file_gestures import _work
from services.file_gestures._line import Mark, mark_of
from services.file_gestures._plan import plan_moves
from services.file_gestures._wanted import Wanted
from services.media_manager._io import MoveStopped
from tests._gestures_bench import Part, back, rename, results, run, tree, write
from tests._media_helpers import single_media_root

pytestmark = pytest.mark.asyncio


@pytest.fixture
def media(monkeypatch, tmp_path) -> Path:
    return single_media_root(monkeypatch, tmp_path).resolve()


def _old_and_new(media: Path) -> tuple[Path, str]:
    write(media / "new" / "Movie.mkv", "better")
    write(media / "new" / "Movie.fr.srt", "its own")
    old = write(media / "Movie.mkv", "old")
    for name in ("Movie.fr.srt", "Movie.en.srt", "Movie.nfo", "Movie-poster.jpg"):
        write(media / name, "of the old one")
    return old, str(media / "new" / "Movie.mkv")


def _replacing(old: Path, source: str) -> Wanted:
    """Both the file and the subtitle of this name, as they are now."""
    beside = old.with_suffix(".fr.srt")
    return Wanted(source, folder=str(old.parent), replaces=mark_of(old), replaces_beside=((beside.name, mark_of(beside)),))


async def test_a_file_is_replaced_only_as_it_was_seen(media):
    old, source = _old_and_new(media)
    seen = mark_of(old)

    refused = await run([Wanted(source, folder=str(media))])
    assert results(refused) == {"Movie.mkv": DESTINATION_EXISTS}
    # What goes with it has a name there too: said as well, and nothing goes before both are agreed to.
    beside = tuple(refused["Movie.mkv"].in_the_way())
    assert beside == (("Movie.fr.srt", mark_of(media / "Movie.fr.srt")),)
    for agreed, code in (
        ({"replaces": Mark(1, 1), "replaces_beside": beside}, TARGET_CHANGED),
        ({"replaces": seen, "replaces_beside": (("Movie.fr.srt", Mark(1, 1)),)}, TARGET_CHANGED),
        ({"replaces": seen}, DESTINATION_EXISTS),
        ({"replaces_beside": beside}, DESTINATION_EXISTS),
    ):
        assert results(await run([Wanted(source, folder=str(media), **agreed)])) == {"Movie.mkv": code}
    assert tree(media)["Movie.mkv"] == "old"
    done = await run([Wanted(source, folder=str(media), replaces=seen, replaces_beside=beside)])

    assert results(done) == {"Movie.mkv": DONE}
    # What went with the old one stays, unless the new one brings its own.
    assert tree(media) == {
        "Movie.mkv": "better", "Movie.fr.srt": "its own",
        "Movie.en.srt": "of the old one", "Movie.nfo": "of the old one", "Movie-poster.jpg": "of the old one",
    }
    assert [one.before.name for one in done["Movie.mkv"].replaced] == ["Movie.mkv", "Movie.fr.srt"]


async def test_a_file_that_came_since_is_not_the_one_to_replace(media):
    """The lines before it can take hours: meanwhile, a download puts a better one there."""
    old, source = _old_and_new(media)
    wanted = [_replacing(old, source)]

    lines = await run(wanted, before=lambda i, step: write(old, "better than both") and None)

    assert (lines["Movie.mkv"].result, lines["Movie.mkv"].blocker) == (TARGET_CHANGED, "Movie.mkv")
    assert tree(media)["Movie.mkv"] == "better than both"
    assert tree(media)["new/Movie.mkv"] == "better"


async def test_a_subtitle_that_came_since_is_not_the_one_to_replace(media):
    old, source = _old_and_new(media)
    before = tree(media)

    lines = await run([_replacing(old, source)], before=lambda i, step: write(media / "Movie.fr.srt", "put right since") and None)

    assert (lines["Movie.mkv"].result, lines["Movie.mkv"].blocker) == (TARGET_CHANGED, "Movie.fr.srt")
    assert tree(media) == before | {"Movie.fr.srt": "put right since"}


async def test_a_subtitle_that_comes_at_the_last_moment_is_kept_beside_the_new_file(media, monkeypatch):
    old, source = _old_and_new(media)
    move = _work._sync_move

    def and_it_comes(src, target, **how):
        move(src, target, **how)
        if target == old:
            write(media / "Movie.fr.srt", "put right since")

    monkeypatch.setattr(_work, "_sync_move", and_it_comes)
    lines = await run([_replacing(old, source)])

    assert lines["Movie.mkv"].result == DONE
    assert (tree(media)["Movie.mkv"], tree(media)["Movie.fr.srt"]) == ("better", "put right since")
    # The one that could not follow is told, not the other as replaced, which an undo does not take for it.
    assert [one.before.name for one in lines["Movie.mkv"].replaced] == ["Movie.mkv"]
    assert tree(media)["new/Movie.fr.srt"] == "its own"
    assert lines["Movie.mkv"].left == ["Movie.fr.srt"]
    await run([back(lines["Movie.mkv"])])
    assert (tree(media)["new/Movie.mkv"], tree(media)["Movie.fr.srt"]) == ("better", "put right since")


@pytest.mark.parametrize("held", [
    # Left behind by a video that is gone, or that of a version in another format.
    ["Movie.fr.srt"], ["Movie.avi", "Movie.fr.srt"],
])
async def test_a_subtitle_alone_in_the_way_is_replaced_once_agreed_to(media, held):
    for name in held:
        write(media / "films" / name, "old")
    write(media / "new/Movie.mkv", "new")
    write(media / "new/Movie.fr.srt", "new")
    asked = {"path": str(media / "new/Movie.mkv"), "folder": str(media / "films")}
    refused = (await run([Wanted(**asked)]))["Movie.mkv"]
    assert (refused.result, refused.blocker) == (DESTINATION_EXISTS, "Movie.fr.srt")
    lines = await run([Wanted(**asked, replaces_beside=tuple(refused.in_the_way()))])
    assert results(lines) == {"Movie.mkv": DONE}
    assert tree(media) == {f"films/{name}": "old" for name in held} | {"films/Movie.mkv": "new", "films/Movie.fr.srt": "new"}


async def test_the_subtitle_two_versions_share_is_replaced_once_agreed_to(media):
    for name in ("Movie.mkv", "Movie.avi", "Movie.fr.srt"):
        write(media / "films" / name, "old")
    write(media / "new/Movie.mkv", "new")
    write(media / "new/Movie.fr.srt", "new")
    lines = await run([_replacing(media / "films/Movie.mkv", str(media / "new/Movie.mkv"))])
    assert results(lines) == {"Movie.mkv": DONE}
    assert tree(media) == {"films/Movie.mkv": "new", "films/Movie.avi": "old", "films/Movie.fr.srt": "new"}


async def test_a_file_that_has_a_line_of_its_own_is_never_replaced(media):
    """Its line frees its name, and what was agreed to for it is not needed."""
    for n in (1, 2, 3):
        write(media / f"E{n}.mkv")
    wanted = [
        Wanted(str(media / f"E{n}.mkv"), name=f"E{n - 1}.mkv", replaces=mark_of(media / f"E{n - 1}.mkv")) for n in (2, 3)
    ]
    lines = await run(wanted)
    assert results(lines) == {"E2.mkv": DONE, "E3.mkv": DONE}
    assert tree(media) == {"E1.mkv": "E2.mkv", "E2.mkv": "E3.mkv"}


async def test_a_file_whose_line_is_refused_is_not_replaced_either(media):
    for n in (1, 2, 3):
        write(media / f"E{n}.mkv")
    before = tree(media)
    lines = await run([
        Wanted(str(media / "E2.mkv"), name="E1.mkv"),
        Wanted(str(media / "E3.mkv"), name="E2.mkv", replaces=mark_of(media / "E2.mkv")),
    ])
    assert set(results(lines).values()) == {DESTINATION_EXISTS}
    assert tree(media) == before


@pytest.mark.parametrize("is_changed", [False, True])
async def test_an_exchange_replaces_the_subtitle_that_was_agreed_to(media, is_changed):
    """The one in the way goes with another version too, which stays: it does not leave with the line of the first."""
    for name in ("A.mkv", "A.fr.srt", "B.mkv", "B.avi", "B.fr.srt"):
        write(media / name)
    first, second = rename(media, ("A.mkv", "B.mkv"), ("B.mkv", "A.mkv"))
    refused = (await run([first, second]))["A.mkv"]
    assert (refused.result, [name for name, _ in refused.in_the_way()]) == (DESTINATION_EXISTS, ["B.fr.srt"])
    first = replace(first, replaces=mark_of(media / "B.mkv"), replaces_beside=tuple(refused.in_the_way()))

    def change(_, step):
        if is_changed and step[0] is Part.BACK:
            write(media / "B.fr.srt", "put right since")

    lines = await run([first, second], before=change)

    assert results(lines) == {"A.mkv": DONE, "B.mkv": DONE}
    held = tree(media)
    assert (held["A.mkv"], held["B.mkv"], held["B.avi"]) == ("B.mkv", "A.mkv", "B.avi")
    if is_changed:
        # Written since: it stays, and the other one is told under the name it waited with.
        assert held["B.fr.srt"] == "put right since"
        assert [held[name] for name in lines["A.mkv"].left] == ["A.fr.srt"]
    else:
        assert (held["B.fr.srt"], len(held)) == ("A.fr.srt", 4)


async def test_a_folder_that_has_the_name_of_a_picture_stops_nothing(media):
    """It cannot be replaced: the page would compare the two for ever."""
    for name in ("new/Movie.mkv", "new/Movie-poster.jpg", "films/Movie-poster.jpg/inside.txt"):
        write(media / name)
    lines = await run([Wanted(str(media / "new/Movie.mkv"), folder=str(media / "films"))])
    assert (results(lines), lines["Movie.mkv"].left) == ({"Movie.mkv": DONE}, ["Movie-poster.jpg"])
    assert tree(media).keys() == {"films/Movie.mkv", "films/Movie-poster.jpg/inside.txt", "new/Movie-poster.jpg"}


async def test_a_subtitle_whose_original_cannot_go_took_its_place_all_the_same(media, monkeypatch):
    """Copied to another disk: what it replaced is gone, and is told so."""
    old, source = _old_and_new(media)
    move = _work._sync_move

    def and_stays(src, target, **how):
        move(src, target, **how)
        if src.suffix == ".srt":
            write(src, "its own")
            raise MoveStopped("source_kept")

    monkeypatch.setattr(_work, "_sync_move", and_stays)
    line = (await run([_replacing(old, source)]))["Movie.mkv"]
    assert (line.result, line.left) == (DONE, ["Movie.fr.srt"])
    assert ([one.before.name for one in line.replaced], len(line.files)) == (["Movie.mkv", "Movie.fr.srt"], 2)


@pytest.mark.parametrize("names", [("movie.mkv", "Movie.mkv"), ("caf\u0065\u0301.mkv", "caf\u00e9.mkv")])
async def test_two_files_that_a_disk_keeps_apart_are_compared(media, names):
    """One letter in capitals, or an accent written otherwise: the second is another file, and not the first one."""
    for name in names:
        write(media / name)
        write(media / name.replace(".mkv", ".fr.srt"))
    if len(tree(media)) < 4:
        pytest.skip("this disk takes them for one")
    source, name = str(media / names[0]), names[1]
    refused = (await run([Wanted(source, name=name)]))[names[0]]
    assert (refused.result, refused.blocker) == (DESTINATION_EXISTS, name)
    agreed = Wanted(source, name=name, replaces=mark_of(media / name), replaces_beside=tuple(refused.in_the_way()))
    assert results(await run([agreed])) == {names[0]: DONE}
    assert tree(media) == {name: names[0], name.replace(".mkv", ".fr.srt"): names[0].replace(".mkv", ".fr.srt")}


async def test_the_old_one_and_its_folder_may_go_meanwhile(media):
    """Somebody deletes them while the gesture waits for its turn: nothing is in the way any more."""
    old, new = write(media / "films/Movie/Movie.mkv", "old"), write(media / "new/Movie.mkv", "better")
    [line], _ = plan_moves([Wanted(str(new), folder=str(old.parent), replaces=mark_of(old))])
    old.unlink()
    old.parent.rmdir()
    assert _work.do(Part.WHOLE, line) == DONE
    assert tree(media) == {"films/Movie/Movie.mkv": "better"}

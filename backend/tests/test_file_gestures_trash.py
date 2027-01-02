"""What a gesture deletes, or takes the place of, waits in the trash of its disk, and comes back when the gesture is taken back."""
from pathlib import Path

import pytest

from constants.duplicate_errors import TRASH_REFUSED
from constants.file_gestures import (
    DESTINATION_EXISTS,
    DONE,
    NOT_DONE,
    NOT_IN_TRASH,
)
from services.duplicate_trash import _gestures, _sweep
from services.duplicate_trash._trash import LEAVING, entries, read_trash
from services.file_gestures import _trash, to_take_back
from services.file_gestures._judge import judge
from services.file_gestures._line import Line, mark_of
from services.file_gestures._plan import plan_deletions, plan_moves
from services.file_gestures._wanted import Wanted
from services.file_gestures._work import do
from services.media_manager import _transfer
from tests._gestures_bench import in_trash, run, tree, write
from tests._media_volumes import root, two_volumes  # noqa: F401
from tests._power_bench import every_stop, watched_power
from tests.test_file_gestures_routes import _ask, _lines, _undo, media  # noqa: F401

TRASH = ".mediakeeper-trash"
URL = "/api/duplicates/trash"
MOVIE = ("Movie.mkv", "Movie.fr.srt", "Movie-poster.jpg")


@pytest.fixture
def two(root, two_volumes) -> Path:  # noqa: F811
    return root.resolve()


def _movie(media: Path, folder: str = "films", content: str | None = None) -> Path:  # noqa: F811
    for name in MOVIE:
        write(media / folder / name, content)
    return media / folder / "Movie.mkv"


async def test_a_deletion_waits_in_the_trash_and_is_taken_back(authed_client, media):  # noqa: F811
    film = _movie(media)
    write(media / "films/Movie.fr.srt.bak")
    for name in ("show/a.mkv", "show/Season 1/b.mkv"):
        write(media / name)
    before = tree(media)

    told = await _ask(authed_client, "trash", {"path": str(film)}, {"path": str(media / "show")}, expected_files=5)

    assert (told["status"], told["done"], told["undoable"]) == ("done", 2, 2)
    assert tree(media).keys() == {"films/Movie.fr.srt.bak"}
    assert sorted(name for name, _ in in_trash(media)) == ["Movie-poster.jpg", "Movie.fr.srt", "Movie.mkv", "a.mkv", "b.mkv"]
    assert [(one["beside"], one["left"]) for one in await _lines(authed_client, told)] == [(2, ["Movie.fr.srt.bak"]), (0, [])]
    # Nothing stands for it, and it will go at the end of its days all the same: somebody asked for it.
    listed = (await authed_client.get(URL)).json()["items"]
    assert {(one["name"], one["state"], one["replaced"], one["left"]) for one in listed} == {
        ("Movie.mkv", "here", True, 30), ("show", "here", True, 30),
    }

    back = (await _undo(authed_client, told)).json()
    assert (back["status"], back["done"]) == ("done", 2)
    assert (tree(media), in_trash(media)) == (before, [])
    assert (await _undo(authed_client, told)).status_code == 409


async def test_what_is_replaced_comes_back_with_the_rest(authed_client, media):  # noqa: F811
    old, new = _movie(media, content="old"), _movie(media, "new", "new")
    before = tree(media)
    line = {"path": str(new), "folder": str(media / "films"), "replaces": {"size": 3, "mtime": old.stat().st_mtime}}
    [refused] = await _lines(authed_client, await _ask(authed_client, "move", line))
    told = await _ask(authed_client, "move", line | {"replaces_beside": refused["existing_beside"]})

    [one] = await _lines(authed_client, told)
    assert (one["result"], sorted(one["replaced"]), one["lost"]) == (DONE, sorted(MOVIE), [])
    assert set(tree(media).values()) == {"new"}
    assert in_trash(media) == sorted((name, "old") for name in MOVIE)

    assert (await _undo(authed_client, told)).json()["status"] == "done"
    assert (tree(media), in_trash(media)) == (before, [])


async def test_what_is_replaced_for_good_is_lost_and_said_so(authed_client, media):  # noqa: F811
    old, new = write(media / "films/a.mkv", "old"), write(media / "new/a.mkv", "new")
    line = {"path": str(new), "folder": str(media / "films"), "replaces": {"size": 3, "mtime": old.stat().st_mtime}}
    told = await _ask(authed_client, "move", line, for_good=True)
    [one] = await _lines(authed_client, told)
    assert (one["replaced"], one["lost"], in_trash(media)) == (["a.mkv"], ["a.mkv"], [])
    assert (await _undo(authed_client, told)).json()["status"] == "done"
    assert tree(media) == {"new/a.mkv": "new"}


@pytest.mark.parametrize("is_replaced", [False, True])
async def test_where_no_trash_is_possible_nothing_is_deleted_instead(media, monkeypatch, is_replaced):  # noqa: F811
    film = _movie(media, content="old")
    new = write(media / "new/Movie.mkv", "new")
    before = tree(media)

    def refuse(*_):
        raise PermissionError("read-only")

    monkeypatch.setattr(_gestures, "write_card", refuse)
    asked = [Wanted(str(new), str(film.parent), replaces=mark_of(film))] if is_replaced else [Wanted(str(film))]
    [line] = (await run(asked, trash=not is_replaced)).values()
    assert line.result == TRASH_REFUSED
    assert tree(media) == before
    assert not (media / TRASH).exists()


async def test_at_the_end_of_its_days_it_goes_whatever_stays(authed_client, media):  # noqa: F811
    told = await _ask(authed_client, "trash", {"path": str(_movie(media))})
    [entry] = read_trash(media / TRASH)
    gone = []
    for day in range(31):
        gone += [(day, one) for one in _sweep.count_a_day(media / TRASH, 30, 1_900_000_000 + day * 86_400)]
    assert [(day, one.entry_id, one.kept) for day, one in gone] == [(30, entry["id"], None)]
    assert not isinstance(_gestures.erase(media / TRASH, entry["id"], by_hand=False), str)

    back = (await _undo(authed_client, told)).json()
    [line] = await _lines(authed_client, back)
    assert (back["status"], line["result"]) == ("partial", NOT_IN_TRASH)


async def test_put_back_from_the_other_page_it_is_no_longer_there_to_take_back(authed_client, media):  # noqa: F811
    told = await _ask(authed_client, "trash", {"path": str(_movie(media))})
    before = in_trash(media)
    [entry] = read_trash(media / TRASH)
    assert (await authed_client.post(f"{URL}/restore", json={"ids": [entry["id"]]})).json()["results"][0]["success"]
    [line] = await _lines(authed_client, (await _undo(authed_client, told)).json())
    assert line["result"] == NOT_IN_TRASH
    assert sorted(tree(media)) == sorted(f"films/{name}" for name, _ in before)


async def test_it_does_not_come_back_beside_another_one(authed_client, media):  # noqa: F811
    """Under another name, nobody would look for it: it waits, and can be taken back once the place is free."""
    film = _movie(media)
    told = await _ask(authed_client, "trash", {"path": str(film)})
    write(film, "another one")
    [line] = await _lines(authed_client, (await _undo(authed_client, told)).json())
    assert (line["result"], line["blocker"]) == (DESTINATION_EXISTS, "Movie.mkv")
    film.unlink()
    assert (await _undo(authed_client, told)).json()["status"] == "done"
    assert sorted(tree(media)) == sorted(f"films/{name}" for name in MOVIE)


async def test_what_could_not_follow_its_video_is_told(media, monkeypatch):  # noqa: F811
    film = _movie(media)
    put = _gestures._put_in_place

    def refuse_pictures(src, target, *, replace):
        if src.suffix == ".jpg":
            raise PermissionError(src)
        put(src, target, replace=replace)

    monkeypatch.setattr(_gestures, "_put_in_place", refuse_pictures)
    [line] = (await run([Wanted(str(film))], trash=True)).values()
    assert (line.result, line.left, [one.before.name for one in line.files]) == (DONE, ["Movie-poster.jpg"], ["Movie.mkv", "Movie.fr.srt"])
    assert tree(media).keys() == {"films/Movie-poster.jpg"}


async def test_the_old_one_comes_back_when_the_new_one_cannot_come(media, monkeypatch):  # noqa: F811
    old, new = write(media / "films/a.mkv", "old"), write(media / "new/a.mkv", "new")
    before = tree(media)
    put = _transfer._put_in_place

    def refuse(src, target, *, replace):
        if target == old and src == new:
            raise PermissionError(target)
        put(src, target, replace=replace)

    monkeypatch.setattr(_transfer, "_put_in_place", refuse)
    [line] = (await run([Wanted(str(new), str(old.parent), replaces=mark_of(old))])).values()
    assert line.result not in {DONE, None}
    assert (tree(media), in_trash(media)) == (before, [])


async def test_between_two_disks_the_old_one_only_leaves_once_the_copy_is_whole(two, monkeypatch):
    """A copy may last an hour, or fail: meanwhile, the library still has the old one."""
    old, new = write(two / "Movies/a.mkv", "old"), write(two / "Downloads/a.mkv", "new")
    copy, seen = _transfer._copy, []

    def look(src, target, half):
        copy(src, target, half)
        seen.append((old.read_text(encoding="utf-8"), in_trash(two)))

    monkeypatch.setattr(_transfer, "_copy", look)
    asked = Wanted(str(new), str(old.parent), replaces=mark_of(old))
    [line] = (await run([asked])).values()
    assert (line.result, seen) == (DONE, [("old", [])])
    assert (tree(two), in_trash(two)) == ({"Movies/a.mkv": "new"}, [("a.mkv", "old")])
    back = await run(to_take_back([(line, None)]))
    assert {one.result for one in back.values()} == {DONE}
    assert (tree(two), in_trash(two)) == ({"Movies/a.mkv": "old", "Downloads/a.mkv": "new"}, [])


async def test_a_line_written_before_the_trash_was_there_is_still_read(media):  # noqa: F811
    lines, _ = plan_moves([Wanted(str(write(media / "a.mkv")), name="b.mkv")])
    told = lines[0].to_json()
    del told["returns"], told["files"][0]["trashed"]
    told["replaced"] = [[str(media / "b.mkv"), [1, 1.0]]]
    line = Line.from_json(0, told, DONE)
    assert (line.returns, line.files[0].trashed, line.replaced[0].trashed) == (False, None, None)
    assert [one.entry_id for one in to_take_back([(line, None)])] == [None]


def _asked(media: Path, kind: str) -> tuple[list[Line], list]:  # noqa: F811
    film, new = media / "films/Movie.mkv", media / "new/Movie.mkv"
    if kind == "a deletion":
        return plan_deletions([Wanted(str(film))], to_trash=True)
    beside = tuple(plan_moves([Wanted(str(new), str(film.parent))])[0][0].in_the_way())
    return plan_moves([Wanted(str(new), str(film.parent), replaces=mark_of(film), replaces_beside=beside)])


@pytest.mark.parametrize("is_taken_back", [False, True], ids=["as it is done", "as it is taken back"])
@pytest.mark.parametrize("kind", ["a deletion", "a replacement"])
def test_cut_short_at_every_write_nothing_is_lost_nor_hidden(media, monkeypatch, kind, is_taken_back):  # noqa: F811
    power, plans = watched_power(monkeypatch), {}

    def prepare() -> None:
        for path in sorted(media.rglob("*"), reverse=True):
            path.unlink() if path.is_file() else path.rmdir()
        for folder, content in (("films", "old"), ("new", "new")):
            _movie(media, folder, content)
        plans["before"] = tree(media)
        plans["lines"], plans["steps"] = _asked(media, kind)
        if is_taken_back:
            for part, line in plans["steps"]:
                line.result = do(part, line)
            plans["lines"], plans["steps"] = plan_moves(to_take_back([(line, None) for line in plans["lines"]]))
        plans["told"] = [line.to_json() for line in plans["lines"]]

    def gesture(_) -> None:
        for part, line in plans["steps"]:
            assert do(part, line) == DONE

    for _, where in every_stop(power, prepare, gesture):
        held = sorted([*tree(media).values(), *(content for _, content in in_trash(media))])
        assert held == sorted(plans["before"].values()), where
        lines = [Line.from_json(rank, told, None) for rank, told in enumerate(plans["told"])]
        for line in reversed(lines):
            line.result = judge(line)
            assert line.result in {DONE, NOT_DONE}, where
        assert not [name for name in tree(media) if "MediaKeeper" in name], where
        assert sorted([*tree(media).values(), *(content for _, content in in_trash(media))]) == held, where
        # Whatever it was told as, the rest of it can be asked, or taken back.
        if is_taken_back:
            for line in lines:
                if line.result == NOT_DONE:
                    assert do(next(part for part, one in plans["steps"] if one.rank == line.rank), line) == DONE, where
        elif lines[0].result == DONE:
            for part, line in plan_moves(to_take_back([(line, None) for line in lines]))[1]:
                assert do(part, line) == DONE, where
        left = tree(media)
        assert {name: left.get(name) for name in plans["before"] if name.endswith(".mkv")} == {
            name: content for name, content in plans["before"].items() if name.endswith(".mkv")
        }, where


def test_an_entry_on_its_way_in_is_left_alone_by_the_daily_task(media, monkeypatch):  # noqa: F811
    """Its card is there, its file not yet: the task is another program, and would take the folder away from under it."""
    film, seen = write(media / "a.mkv"), []
    put = _gestures._put_in_place

    def while_the_task_passes(src, target, *, replace):
        seen.append(_sweep.count_a_day(media / TRASH, 30, _gestures.time.time()))
        put(src, target, replace=replace)

    monkeypatch.setattr(_gestures, "_put_in_place", while_the_task_passes)
    lines, steps = plan_deletions([Wanted(str(film))], to_trash=True)
    assert [do(part, line) for part, line in steps] == [DONE]
    assert seen == [[]]
    assert in_trash(media) == [("a.mkv", "a.mkv")]


def test_one_that_is_being_deleted_does_not_come_back(media):  # noqa: F811
    lines, steps = plan_deletions([Wanted(str(write(media / "a.mkv")))], to_trash=True)
    for part, line in steps:
        line.result = do(part, line)
    [entry] = entries(media / TRASH)
    entry.rename(entry.with_name(entry.name + LEAVING))
    [back], _ = plan_moves(to_take_back([(line, None) for line in lines]))
    assert (back.result or _trash.take_out(back)) == NOT_IN_TRASH


async def test_two_mounts_of_one_disk_are_found_out_by_trying(two, monkeypatch):
    """Their device is the same, and the rename is refused all the same: the old one comes back, then leaves for good."""
    old, new = write(two / "Movies/a.mkv", "old"), write(two / "Downloads/a.mkv", "new")
    assert old.stat().st_dev == new.stat().st_dev
    [line] = (await run([Wanted(str(new), str(old.parent), replaces=mark_of(old))])).values()
    assert (line.result, tree(two), in_trash(two)) == (DONE, {"Movies/a.mkv": "new"}, [("a.mkv", "old")])
    assert len(entries(two / TRASH)) == 1


async def test_from_another_disk_the_old_one_is_not_disturbed_before(two, monkeypatch):
    old, new = write(two / "Movies/a.mkv", "old"), write(two / "Downloads/a.mkv", "new")
    lstat, left = Path.lstat, []
    monkeypatch.setattr(Path, "lstat", lambda path: _Elsewhere(lstat(path)) if path == new else lstat(path))
    put = _trash.put_asked
    monkeypatch.setattr(_trash, "put_asked", lambda *asked: left.append(new.exists()) or put(*asked))
    monkeypatch.setattr(_transfer, "is_unchanged", lambda *_: True)
    [line] = (await run([Wanted(str(new), str(old.parent), replaces=mark_of(old))])).values()
    assert (line.result, left) == (DONE, [True])


class _Elsewhere:
    """What a disk tells of a file, as if it were on another one."""

    def __init__(self, found) -> None:
        self._found, self.st_dev = found, found.st_dev + 1

    def __getattr__(self, name):
        return getattr(self._found, name)

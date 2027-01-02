"""A copy to another disk that has no room for it: refused before a byte is written there."""
import asyncio
import shutil
import threading
from collections import namedtuple
from pathlib import Path
from types import SimpleNamespace

import pytest

from services import media_manager
from services.file_gestures import Wanted, to_take_back
from services.media_manager import _room
from tests._gestures_bench import run
from tests._media_helpers import files_left, write_file
from tests._media_volumes import root, two_volumes  # noqa: F401 -- fixtures

pytestmark = pytest.mark.asyncio
Usage = namedtuple("Usage", "total used free")


def _free(monkeypatch, free: int, total: int = 1000) -> None:
    monkeypatch.setattr(shutil, "disk_usage", lambda _: Usage(total, total - free, free))


@pytest.mark.parametrize(("free", "is_moved"), [(120, True), (119, False), (0, False)])
async def test_a_file_goes_only_where_there_is_room(root, two_volumes, monkeypatch, free, is_moved):  # noqa: F811
    """A hundred bytes, and two per cent of the disk left to the others."""
    source = write_file(root / "Downloads" / "a.mkv", "x" * 100)
    _free(monkeypatch, free)
    told = await media_manager.move_file(str(source), str(root / "Movies"))
    assert told.get("error") == (None if is_moved else "not_enough_room")
    assert files_left(root).keys() == ({"Movies/a.mkv"} if is_moved else {"Downloads/a.mkv"})


async def test_all_that_a_folder_holds_is_counted(root, two_volumes, monkeypatch):  # noqa: F811
    for name in ("S01/a.mkv", "S02/b.mkv"):
        write_file(root / "Downloads/Show" / name, "x" * 60)
    _free(monkeypatch, 130)
    told = await media_manager.move_file(str(root / "Downloads/Show"), str(root / "Movies"))
    assert told["error"] == "not_enough_room"
    assert files_left(root).keys() == {"Downloads/Show/S01/a.mkv", "Downloads/Show/S02/b.mkv"}


async def test_on_one_disk_nothing_is_copied_so_nothing_is_refused(root, monkeypatch):  # noqa: F811
    source = write_file(root / "Downloads" / "a.mkv", "x" * 100)
    _free(monkeypatch, 0)
    assert "error" not in await media_manager.move_file(str(source), str(root / "Movies"))


async def test_a_disk_that_says_nothing_of_its_size_is_trusted_too(root, two_volumes, monkeypatch):  # noqa: F811
    source = write_file(root / "Downloads" / "a.mkv", "x")
    _free(monkeypatch, 0, total=0)
    assert "error" not in await media_manager.move_file(str(source), str(root / "Movies"))


async def test_a_disk_that_does_not_say_is_trusted(root, two_volumes, monkeypatch):  # noqa: F811
    source = write_file(root / "Downloads" / "a.mkv", "x")

    def silent(_):
        raise OSError("not supported")

    monkeypatch.setattr(shutil, "disk_usage", silent)
    assert "error" not in await media_manager.move_file(str(source), str(root / "Movies"))


@pytest.fixture
def gestures(root, two_volumes):  # noqa: F811
    return root.resolve()


async def test_a_subtitle_does_not_leave_without_its_video(gestures, monkeypatch):
    """It has room, and the film has none: both stay. What comes back has the room it left, were the disk almost full."""
    for name in ("a.mkv", "a.fr.srt"):
        write_file(gestures / "Downloads" / name, "x" * (100 if name == "a.mkv" else 1))
    before = files_left(gestures)
    _free(monkeypatch, 60)
    line = (await run([Wanted(str(gestures / "Downloads/a.mkv"), str(gestures / "Movies/A (2019)"))]))["a.mkv"]
    assert (line.result, line.left) == ("not_enough_room", [])
    assert files_left(gestures) == before
    # The folder it was to have is not left empty in the library.
    assert not (gestures / "Movies/A (2019)").exists()


async def test_taken_back_a_file_needs_no_more_than_the_room_it_left(gestures, monkeypatch):
    source = write_file(gestures / "Downloads/a.mkv", "x" * 100)
    _free(monkeypatch, 500)
    line = (await run([Wanted(str(source), str(gestures / "Movies"))]))["a.mkv"]
    _free(monkeypatch, 110)
    taken_back = await run(to_take_back([(line, None)]))
    assert [one.result for one in taken_back.values()] == ["done"]
    assert files_left(gestures).keys() == {"Downloads/a.mkv"}


async def test_all_that_goes_with_a_file_is_counted_before_the_first_copy(gestures, monkeypatch):
    for name in ("a.mkv", "a.fr.srt"):
        write_file(gestures / "Downloads" / name, "x" * 60)
    _free(monkeypatch, 130)
    monkeypatch.setattr(Path, "lstat", lambda path: _far(path, path.stat(follow_symlinks=False)))
    with pytest.raises(OSError, match="not_enough_room"):
        _room.refuse_unless_room([gestures / "Downloads" / name for name in ("a.mkv", "a.fr.srt")], gestures / "Movies/New")


def _far(path: Path, found):
    """The downloads on another disk."""
    return SimpleNamespace(st_dev=found.st_dev + ("Downloads" in path.parts), st_mode=found.st_mode, st_size=found.st_size,
                           st_mtime_ns=found.st_mtime_ns, st_ctime_ns=found.st_ctime_ns, st_nlink=found.st_nlink)


async def test_the_copies_under_way_are_counted_for_what_they_still_have_to_write(tmp_path, monkeypatch):
    """Two at once would each find the room, and fill the disk together."""
    _free(monkeypatch, 170)
    first, second = tmp_path / "one" / "content", tmp_path / "two" / "content"
    for copy in (first, second):
        copy.parent.mkdir()
    begun, over = threading.Event(), threading.Event()

    def copying() -> None:
        with _room.room_for(first, [100, 0]):
            begun.set()
            over.wait(30)

    task = asyncio.create_task(asyncio.to_thread(copying))
    await asyncio.to_thread(begun.wait, 30)
    try:
        with pytest.raises(OSError, match="not_enough_room"), _room.room_for(second, [60, 0]):
            pass
        # Forty bytes of the first are on the disk, and no longer promised.
        (first.parent / "half").write_text("x" * 40)
        with _room.room_for(second, [60, 0]):
            pass
    finally:
        over.set()
        await task
    with _room.room_for(second, [150, 0]):
        pass
    assert _room._going == {}

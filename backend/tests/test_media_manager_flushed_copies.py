"""A copy reaches the disk before its source goes: the disk has the last word."""
from __future__ import annotations

import errno
import os
from pathlib import Path

import pytest

from services import media_manager
from tests._media_helpers import files_left, write_file
from tests._media_volumes import root, two_volumes  # noqa: F401 -- fixtures

pytestmark = pytest.mark.asyncio


@pytest.fixture
def flushed(monkeypatch, tmp_path):
    """The folders flushed, by name, as on Linux: Windows does not open them, a file stands for each."""
    names: list[str] = []
    handles: dict[int, str] = {}
    open_, fsync = os.open, os.fsync
    names_refused: dict[str, int] = {}

    def open_folder(path, flags, *args, **options):
        if not Path(path).is_dir():
            return open_(path, flags, *args, **options)
        handle = open_(tmp_path / f"folder {len(names)}", os.O_RDWR | os.O_CREAT)
        handles[handle] = Path(path).name
        return handle

    def flush(handle):
        name = handles.pop(handle, None)
        if name is None:
            names.append("a file")
            return fsync(handle)
        names.append(name)
        if why := names_refused.get(name):
            raise OSError(why, os.strerror(why))

    monkeypatch.setattr(os, "open", open_folder)
    monkeypatch.setattr(os, "fsync", flush)
    return names, names_refused


async def test_everything_copied_reaches_the_disk_before_the_source_goes(root, two_volumes, flushed, monkeypatch):
    show = root / "Downloads" / "Test Show"
    for season in ("S01", "S02"):
        write_file(show / season / "E01.mkv", season)
    names, _refused = flushed
    remove, before_it = os.unlink, []

    def unlink(path, **options):
        if show in Path(path).parents and not before_it:
            before_it.extend(names)
        remove(path, **options)

    monkeypatch.setattr(os, "unlink", unlink)

    assert (await media_manager.move_file(str(show), str(root / "Movies")))["success"] is True
    # The two episodes, the two seasons, the show under its passing name, then the folder it lands in.
    assert sorted(before_it[:-1]) == ["S01", "S02", "a file", "a file", "content"]
    assert before_it[-1] == "Movies"


@pytest.mark.parametrize("why", [errno.EIO, errno.ENOSPC, errno.EROFS])
async def test_a_disk_that_cannot_keep_the_new_name_leaves_the_source(root, two_volumes, flushed, why):
    movie = write_file(root / "Downloads" / "Test Movie.mkv", "only copy")
    flushed[1]["Movies"] = why

    assert await media_manager.move_file(str(movie), str(root / "Movies")) == {"error": "source_kept"}
    assert movie.read_text() == "only copy"


async def test_a_disk_that_cannot_keep_the_copied_folders_moves_nothing(root, two_volumes, flushed):
    write_file(root / "Downloads" / "Test Show" / "S01" / "E01.mkv", "episode 1")
    flushed[1]["S01"] = errno.EIO

    result = await media_manager.move_file(str(root / "Downloads" / "Test Show"), str(root / "Movies"))

    assert result == {"error": "move_failed"}
    assert files_left(root) == {"Downloads/Test Show/S01/E01.mkv": "episode 1"}


async def test_a_system_that_cannot_flush_a_folder_still_moves(root, two_volumes, flushed):
    movie = write_file(root / "Downloads" / "Test Movie.mkv", "only copy")
    flushed[1]["Movies"] = errno.EINVAL

    assert (await media_manager.move_file(str(movie), str(root / "Movies")))["success"] is True
    assert files_left(root) == {"Movies/Test Movie.mkv": "only copy"}

"""A copy reaches the disk before its source goes: the disk has the last word."""
from __future__ import annotations

import errno
import os
import shutil
from pathlib import Path

import pytest

from services import media_manager
from tests._media_helpers import files_left, start_again, write_file
from tests._media_volumes import root, two_volumes  # noqa: F401 -- fixtures

pytestmark = pytest.mark.asyncio


@pytest.fixture
def flushed(monkeypatch, tmp_path):
    """The folders flushed, by name, and the answers some of them must give."""
    names: list[str] = []
    refused: dict[str, int] = {}
    folders: dict[int, str] = {}
    open_, fsync, close = os.open, os.fsync, os.close

    def open_folder(path, flags, *args, **options):
        try:
            handle = open_(path, flags, *args, **options)
        except PermissionError:  # Windows opens no folder: a file stands for it
            if not Path(path).is_dir():
                raise
            handle = open_(tmp_path / f"folder {len(names)}", os.O_RDWR | os.O_CREAT)
        if Path(path).is_dir():
            folders[handle] = Path(path).name
        return handle

    def flush(handle):
        names.append(folders.get(handle, "a file"))
        if why := refused.get(names[-1]):
            raise OSError(why, os.strerror(why))
        fsync(handle)

    def close_folder(handle):
        folders.pop(handle, None)
        close(handle)

    monkeypatch.setattr(os, "open", open_folder)
    monkeypatch.setattr(os, "fsync", flush)
    monkeypatch.setattr(os, "close", close_folder)
    return names, refused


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
    # The note of the copy. Then the two episodes, the two seasons, the show under its passing name, and last the
    # folder it lands in.
    assert before_it[:2] == ["a file", "notes"]
    assert sorted(before_it[2:-1]) == ["S01", "S02", "a file", "a file", "content"]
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


async def test_a_disk_gone_read_only_is_cleared_at_the_next_start(root, two_volumes, flushed, monkeypatch):
    """What an error of the disk often ends in: then nothing can be erased either."""
    write_file(root / "Downloads" / "Test Show" / "S01" / "E01.mkv", "episode 1")
    flushed[1]["S01"] = errno.EIO

    def read_only(*_args, **_how):
        raise OSError(errno.EROFS, "Read-only file system")

    with monkeypatch.context() as broken:
        broken.setattr(shutil, "rmtree", read_only)
        result = await media_manager.move_file(str(root / "Downloads" / "Test Show"), str(root / "Movies"))
    assert result == {"error": "move_failed"}
    assert files_left(root / "Downloads") == {"Test Show/S01/E01.mkv": "episode 1"}
    assert len(os.listdir(root / "Movies")) == 1

    start_again()

    assert files_left(root) == {"Downloads/Test Show/S01/E01.mkv": "episode 1"}
    assert os.listdir(root / "Movies") == []

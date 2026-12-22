"""A name is taken in one call that refuses it when something has it: nothing to undo, nothing to erase.

On Linux the first tests go through the real ``renameat2``; elsewhere, through what stands for it.
"""
from __future__ import annotations

import ctypes
import errno
import os
import sys
from pathlib import Path

import pytest

from services import media_manager
from services.media_manager import _free_name, _io
from services.media_manager._free_name import rename_unless_taken
from tests._media_helpers import files_left, needs_symlinks, write_file
from tests._media_volumes import root  # noqa: F401 -- fixture


@pytest.mark.skipif(sys.platform != "linux", reason="the call is the one of Linux")
def test_linux_has_the_call():
    assert _free_name._renameat2 is not None


def test_a_file_and_a_folder_take_a_free_name(tmp_path):
    movie = write_file(tmp_path / "a" / "é ' 1.mkv", "movie")
    (tmp_path / "b").mkdir()

    assert rename_unless_taken(movie, tmp_path / "b" / "ü 2.mkv") is True
    assert rename_unless_taken(tmp_path / "b", tmp_path / "c") is True

    assert files_left(tmp_path) == {"c/ü 2.mkv": "movie"}


@pytest.mark.parametrize("kind", ["file", "empty folder", "full folder"])
@pytest.mark.parametrize("moved", ["file", "folder"])
def test_a_taken_name_is_refused(tmp_path, moved, kind):
    source = write_file(tmp_path / "a" / "Test Movie.mkv", "moved")
    source = source if moved == "file" else source.parent
    target = tmp_path / "target"
    match kind:
        case "file":
            target.write_text("there")
        case "empty folder":
            target.mkdir()
        case "full folder":
            write_file(target / "E01.mkv", "there")
    before = files_left(tmp_path)

    with pytest.raises(FileExistsError):
        rename_unless_taken(source, target)

    assert files_left(tmp_path) == before
    assert target.exists()


@needs_symlinks
def test_a_link_leading_nowhere_has_its_name_too(tmp_path):
    movie = write_file(tmp_path / "Test Movie.mkv", "movie")
    (tmp_path / "link").symlink_to(tmp_path / "nowhere")

    with pytest.raises(FileExistsError):
        rename_unless_taken(movie, tmp_path / "link")
    assert rename_unless_taken(tmp_path / "link", tmp_path / "other") is True
    assert os.readlink(tmp_path / "other") == str(tmp_path / "nowhere")


@pytest.mark.skipif(sys.platform != "linux", reason="only Linux keeps such a name")
def test_a_name_in_an_old_encoding_goes_through(tmp_path):
    movie = write_file(tmp_path / "Am\udce9lie.avi", "movie")

    assert rename_unless_taken(movie, tmp_path / "Vieux \udce9.avi") is True
    assert os.listdir(os.fsencode(tmp_path)) == [b"Vieux \xe9.avi"]


def _answers(monkeypatch, code: int) -> None:
    """A Linux whose call answers this error."""
    def refused(*_args):
        ctypes.set_errno(code)
        return -1

    monkeypatch.setattr(_free_name, "_renameat2", refused)


@pytest.mark.parametrize("code", [errno.EINVAL, errno.ENOSYS])
def test_a_volume_that_does_not_know_the_call_says_so(tmp_path, monkeypatch, code):
    movie = write_file(tmp_path / "Test Movie.mkv", "movie")
    _answers(monkeypatch, code)

    assert rename_unless_taken(movie, tmp_path / "other.mkv") is False
    assert files_left(tmp_path) == {"Test Movie.mkv": "movie"}


@pytest.mark.parametrize("code", [errno.EXDEV, errno.EACCES, errno.EIO, errno.EEXIST])
def test_any_other_answer_is_raised_as_it_is(tmp_path, monkeypatch, code):
    movie = write_file(tmp_path / "Test Movie.mkv", "movie")
    _answers(monkeypatch, code)

    with pytest.raises(OSError) as raised:
        rename_unless_taken(movie, tmp_path / "other.mkv")
    assert raised.value.errno == code


def test_a_null_byte_never_reaches_the_call(tmp_path, monkeypatch):
    called = []
    monkeypatch.setattr(_free_name, "_renameat2", lambda *args: called.append(args) or 0)

    with pytest.raises(ValueError):
        rename_unless_taken(tmp_path / "Test Movie.mkv", Path(f"{tmp_path}/Test\0Movie.mkv"))
    assert called == []


@pytest.mark.asyncio
@pytest.mark.parametrize("known", [True, False], ids=["one call", "look then rename"])
async def test_a_move_erases_nothing_of_its_own(root, monkeypatch, known):
    """No second name to remove afterwards: a source replaced meanwhile would go with it."""
    movie = write_file(root / "Downloads" / "Test Movie.mkv", "only copy")
    if not known:
        monkeypatch.setattr(_io, "rename_unless_taken", lambda _src, _target: False)

    def never(*_args, **_how):
        raise AssertionError("a plain rename neither links nor erases")

    for name in ("link", "symlink", "unlink", "remove"):
        monkeypatch.setattr(os, name, never)

    assert (await media_manager.move_file(str(movie), str(root / "Movies")))["success"] is True
    assert files_left(root) == {"Movies/Test Movie.mkv": "only copy"}

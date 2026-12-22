"""A copy between two volumes cut short by a brutal stop is cleared at the next start."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from services import media_manager
from services.media_manager import _scratch
from services.media_manager._copies import state_of
from tests._media_helpers import files_left, single_media_root, write_file

_BACKEND = Path(__file__).resolve().parents[1]

# Killed in the middle of the copy: no ``finally`` runs, as when a container is.
_KILLED_WHILE_COPYING = """
import asyncio, errno, os, shutil, sys
from pathlib import Path
from services import media_manager
from services.media_manager import _scratch

root, notes = Path(sys.argv[1]), Path(sys.argv[2])
_scratch._NOTES_DIR = notes
media_manager.categories._categories_cache[:] = [{"key": "media", "label": "media", "path": str(root)}]

def other_volume(src, dst):
    raise OSError(errno.EXDEV, "Invalid cross-device link")

def half_a_copy(src, dst, **options):
    Path(dst).write_text("ne")
    os._exit(9)

os.replace, shutil.copyfile = other_volume, half_a_copy
asyncio.run(media_manager.move_file_overwrite(str(root / "Downloads" / "Test Movie.mkv"), str(root / "Movies")))
"""


@pytest.fixture
def root(monkeypatch, tmp_path) -> Path:
    monkeypatch.setattr(_scratch, "_NOTES_DIR", tmp_path / "notes")
    return single_media_root(monkeypatch, tmp_path).resolve()


def test_a_copy_killed_half_way_loses_nothing_and_is_cleared_at_the_next_start(root):
    write_file(root / "Downloads" / "Test Movie.mkv", "new")
    write_file(root / "Movies" / "Test Movie.mkv", "old")
    before = files_left(root)

    killed = subprocess.run(
        [sys.executable, "-c", _KILLED_WHILE_COPYING, str(root), str(_scratch._NOTES_DIR)],
        cwd=_BACKEND, check=False, timeout=60,
    )

    assert killed.returncode == 9
    left = files_left(root)
    assert before.items() < left.items()
    assert all(name.startswith("Movies/.mediakeeper-") for name in left.keys() - before.keys())

    media_manager.clear_interrupted_copies()

    assert files_left(root) == before
    assert os.listdir(root / "Movies") == ["Test Movie.mkv"]
    assert os.listdir(_scratch._NOTES_DIR) == []


def _note(name: str, path: Path) -> Path:
    _scratch._NOTES_DIR.mkdir(exist_ok=True)
    note = _scratch._NOTES_DIR / name
    told = {"scratch": str(path), "source": "nowhere", "target": "Test Movie.mkv", "state": [40, 0]}
    note.write_text(json.dumps(told))
    return note


def _killed_after_the_copy(source: Path, target: Path) -> None:
    """What is on the disk when the application is killed between the copy and the rename."""
    write_file(_scratch.scratch_beside(target, source, state_of(source)).__enter__(), source.read_text())


def test_the_next_start_keeps_the_only_copy_left(root):
    """The source went away between the stop and the start."""
    source = write_file(root / "Downloads" / "Test Movie.mkv", "whole film")
    write_file(root / "Movies" / "Test Movie.mkv", "old")
    _killed_after_the_copy(source, root / "Movies" / "Test Movie.mkv")
    source.unlink()

    media_manager.clear_interrupted_copies()

    assert files_left(root) == {
        "Movies/Test Movie.mkv": "old", "Movies/Test Movie (MediaKeeper).mkv": "whole film",
    }
    assert os.listdir(_scratch._NOTES_DIR) == []


def test_the_next_start_erases_a_copy_whose_source_is_whole(root):
    source = write_file(root / "Downloads" / "Test Movie.mkv", "whole film")
    (root / "Movies").mkdir()
    _killed_after_the_copy(source, root / "Movies" / "Test Movie.mkv")

    media_manager.clear_interrupted_copies()

    assert files_left(root) == {"Downloads/Test Movie.mkv": "whole film"}
    assert os.listdir(root / "Movies") == []


def test_an_unreadable_note_does_not_stop_the_others(root):
    source = write_file(root / "Downloads" / "Test Movie.mkv", "whole film")
    (root / "Movies").mkdir()
    _killed_after_the_copy(source, root / "Movies" / "Test Movie.mkv")
    (_scratch._NOTES_DIR / ".a").write_text("not a note")

    media_manager.clear_interrupted_copies()

    assert os.listdir(root / "Movies") == []
    assert os.listdir(_scratch._NOTES_DIR) == [".a"]


def test_a_note_never_removes_anything_but_a_scratch_folder(root, tmp_path):
    name = f".mediakeeper-{'0' * 32}.part"
    movie = write_file(root / "Movies" / "Test Movie.mkv", "only copy")
    write_file(tmp_path / "outside" / name / "content", "out of the media folders")
    _note("Test Movie.mkv", movie)
    _note(name, tmp_path / "outside" / name)

    media_manager.clear_interrupted_copies()

    assert movie.exists()
    assert (tmp_path / "outside" / name / "content").exists()


def test_a_note_waits_for_a_volume_that_is_not_there(root):
    name = f".mediakeeper-{'0' * 32}.part"
    note = _note(name, root / "Unplugged" / name)

    media_manager.clear_interrupted_copies()
    assert note.exists()

    write_file(root / "Unplugged" / name / "content", "half a copy")
    media_manager.clear_interrupted_copies()

    assert not note.exists()
    assert os.listdir(root / "Unplugged") == []


def test_a_volume_that_leaves_during_the_copy_is_cleared_once_back(root):
    target = root / "Unplugged" / "Test Movie.mkv"
    target.parent.mkdir()
    source = write_file(root / "Test Movie.mkv", "whole film")
    with _scratch.scratch_beside(target, source, state_of(source)) as copy:
        write_file(copy, "half a copy")
        (root / "Unplugged").rename(root / "elsewhere")
    (root / "elsewhere").rename(root / "Unplugged")
    assert len(files_left(root)) == 3

    media_manager.clear_interrupted_copies()

    assert os.listdir(root / "Unplugged") == []


def test_starting_without_any_note_is_fine(root):
    media_manager.clear_interrupted_copies()
    assert not _scratch._NOTES_DIR.exists()

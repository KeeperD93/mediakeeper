"""No move, extraction or merge makes a file disappear that nobody agreed to replace.

Runs the real services on a real folder: what matters is what is left on the
disk afterwards, whatever the answer says.
"""
from __future__ import annotations

import asyncio
import shutil
from pathlib import Path

import pytest

from services import media_manager
from services.media_manager import move as move_mod
from services.media_manager import rename as rename_mod
from tests._media_helpers import files_left as _files
from tests._media_helpers import single_media_root
from tests._media_helpers import write_file as _write

pytestmark = pytest.mark.asyncio


@pytest.fixture
def root(monkeypatch, tmp_path) -> Path:
    return single_media_root(monkeypatch, tmp_path)


@pytest.mark.parametrize("move", [media_manager.move_file, media_manager.move_file_overwrite])
async def test_a_file_moved_into_its_own_folder_stays(root, move):
    movie = _write(root / "A" / "Test Movie.mkv", "only copy")

    assert await move(str(movie), str(root / "A")) == {"error": "already_in_folder"}
    assert _files(root) == {"A/Test Movie.mkv": "only copy"}


async def test_a_plain_move_leaves_what_carries_the_name(root):
    movie = _write(root / "A" / "Test Movie.mkv", "new")
    _write(root / "B" / "Test Movie.mkv", "old")

    assert await media_manager.move_file(str(movie), str(root / "B")) == {
        "error": "destination_exists"
    }
    assert _files(root) == {"A/Test Movie.mkv": "new", "B/Test Movie.mkv": "old"}


async def test_an_agreed_replacement_still_replaces(root):
    movie = _write(root / "A" / "Test Movie.mkv", "new")
    _write(root / "B" / "Test Movie.mkv", "old")

    result = await media_manager.move_file_overwrite(str(movie), str(root / "B"))

    assert result["overwritten"] is True
    assert _files(root) == {"B/Test Movie.mkv": "new"}


async def test_a_whole_folder_is_never_replaced(root):
    _write(root / "A" / "Test Show" / "S03E01.mkv", "season 3")
    _write(root / "B" / "Test Show" / "S01E01.mkv", "season 1")

    result = await media_manager.move_file_overwrite(str(root / "A" / "Test Show"), str(root / "B"))

    assert result == {"error": "folder_not_replaced"}
    assert _files(root) == {
        "A/Test Show/S03E01.mkv": "season 3", "B/Test Show/S01E01.mkv": "season 1",
    }


async def test_a_file_leaving_a_folder_of_its_own_name_is_not_lost(root):
    """The target is the folder the file sits in: replacing it deletes both."""
    movie = _write(root / "Test Movie.mkv" / "Test Movie.mkv", "only copy")

    result = await media_manager.move_file_overwrite(str(movie), str(root))

    assert result == {"error": "folder_not_replaced"}
    assert _files(root) == {"Test Movie.mkv/Test Movie.mkv": "only copy"}


async def test_two_files_of_one_name_moved_together_both_survive(root, monkeypatch):
    first = _write(root / "S01" / "Episode 1.mkv", "season 1")
    second = _write(root / "S02" / "Episode 1.mkv", "season 2")
    (root / "All").mkdir()
    real_move = move_mod._fast_move

    async def slow_move(src: str, target: str, **how: bool) -> None:
        # The place is still empty when the second move looks at it.
        await asyncio.sleep(0.05)
        await real_move(src, target, **how)

    monkeypatch.setattr(move_mod, "_fast_move", slow_move)

    results = await asyncio.gather(*(
        media_manager.move_file(str(f), str(root / "All")) for f in (first, second)
    ))

    assert sorted(r.get("error") or "moved" for r in results) == ["destination_exists", "moved"]
    assert sorted(_files(root).values()) == ["season 1", "season 2"]


async def test_a_move_that_fails_gives_its_place_back(root, monkeypatch):
    movie = _write(root / "A" / "Test Movie.mkv", "only copy")
    (root / "B").mkdir()

    async def refused(_src: str, _target: str, **_how: bool) -> None:
        raise OSError("disk full")

    with monkeypatch.context() as broken:
        broken.setattr(move_mod, "_fast_move", refused)
        assert await media_manager.move_file(str(movie), str(root / "B")) == {"error": "move_failed"}

    assert (await media_manager.move_file(str(movie), str(root / "B")))["success"] is True


async def test_a_merge_leaves_the_files_both_folders_have(root):
    _write(root / "Old" / "S01" / "E01.mkv", "old")
    _write(root / "Old" / "S01" / "E02.mkv", "only here")
    _write(root / "New" / "S01" / "E01.mkv", "new")

    result = await media_manager.apply_rename(str(root / "Old"), "New", merge=True)

    assert result == {"error": "merge_kept_same_names"}
    assert _files(root) == {
        "Old/S01/E01.mkv": "old", "New/S01/E01.mkv": "new", "New/S01/E02.mkv": "only here",
    }


async def test_a_merge_does_not_stop_at_what_the_system_writes_again(root):
    """Every folder of some NAS holds one of these: kept, no merge would ever end."""
    for folder in ("Old", "New"):
        _write(root / folder / "@eaDir" / "thumb.jpg", folder)
        _write(root / folder / ".DS_Store", folder)
    _write(root / "Old" / "E01.mkv", "episode")

    result = await media_manager.apply_rename(str(root / "Old"), "New", merge=True)

    assert result["merged"] is True
    assert not (root / "Old").exists()
    assert (root / "New" / "E01.mkv").read_text() == "episode"


async def test_a_file_landing_during_a_merge_is_not_deleted_with_the_folder(root, monkeypatch):
    _write(root / "Old" / "E01.mkv", "episode 1")
    (root / "New").mkdir()
    real_move = rename_mod._fast_move

    async def move_while_another_lands(src: str, target: str, **how: bool) -> None:
        _write(root / "Old" / "E02.mkv", "just landed")
        await real_move(src, target, **how)

    monkeypatch.setattr(rename_mod, "_fast_move", move_while_another_lands)

    result = await media_manager.apply_rename(str(root / "Old"), "New", merge=True)

    assert result == {"error": "merge_kept_same_names"}
    assert _files(root) == {"New/E01.mkv": "episode 1", "Old/E02.mkv": "just landed"}


async def test_a_file_landing_as_the_merged_folder_goes_stays(root, monkeypatch):
    """After the last look at the folder, and before it is gone."""
    _write(root / "Old" / "E01.mkv", "episode 1")
    (root / "New").mkdir()

    def after_a_landing(remove):
        def land_then_remove(folder, *args, **options):
            _write(root / "Old" / "E02.mkv", "just landed")
            remove(folder, *args, **options)
        return land_then_remove

    monkeypatch.setattr(Path, "rmdir", after_a_landing(Path.rmdir))
    monkeypatch.setattr(shutil, "rmtree", after_a_landing(shutil.rmtree))

    result = await media_manager.apply_rename(str(root / "Old"), "New", merge=True)

    assert result == {"error": "merge_kept_same_names"}
    assert _files(root) == {"New/E01.mkv": "episode 1", "Old/E02.mkv": "just landed"}

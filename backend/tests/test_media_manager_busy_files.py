"""While a move, a rename or a deletion is at work, nothing else touches the same files.

One operation is held half way, another is asked for meanwhile; both then end,
and what matters is what is left on the disk.
"""
from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from pathlib import Path

import pytest

from services import media_manager
from services.media_manager import _claims
from services.media_manager import move as move_mod
from services.media_manager import rename as rename_mod
from tests._media_helpers import files_left, link_folder, single_media_root, write_file

pytestmark = pytest.mark.asyncio

_BUSY = {"error": "item_busy"}


@pytest.fixture
def root(monkeypatch, tmp_path) -> Path:
    return single_media_root(monkeypatch, tmp_path)


@pytest.fixture
def meanwhile(monkeypatch):
    """Run ``other`` while ``first`` has its step ``name`` still to do."""
    async def run(module, name: str, first: Awaitable, other: Callable[[], Awaitable]) -> tuple:
        step = getattr(module, name)
        reached, go_on = asyncio.Event(), asyncio.Event()

        async def held(*args, **how):
            reached.set()
            await go_on.wait()
            return await step(*args, **how)

        with monkeypatch.context() as patched:
            patched.setattr(module, name, held)
            task = asyncio.ensure_future(first)
            await asyncio.wait_for(reached.wait(), 5)
        answer = await other()
        go_on.set()
        return await task, answer

    return run


_WHILE_MOVED = {
    "deleted": lambda root: media_manager.delete_file(str(root / "Downloads" / "Test Show" / "E01.mkv")),
    "its folder deleted": lambda root: media_manager.delete_file(str(root / "Downloads" / "Test Show")),
    "renamed": lambda root: media_manager.apply_rename(str(root / "Downloads" / "Test Show" / "E01.mkv"), "E1.mkv"),
    "its folder renamed": lambda root: media_manager.apply_rename(str(root / "Downloads" / "Test Show"), "Show"),
    "its folder moved": lambda root: media_manager.move_file(str(root / "Downloads" / "Test Show"), str(root / "Films")),
    "replaced": lambda root: media_manager.move_file_overwrite(
        str(root / "Newer" / "E01.mkv"), str(root / "Downloads" / "Test Show"),
    ),
    "the folder it goes to deleted": lambda root: media_manager.delete_file(str(root / "Series")),
    "the folder it goes to renamed": lambda root: media_manager.apply_rename(str(root / "Series"), "Shows"),
}


@pytest.mark.parametrize("other", _WHILE_MOVED.values(), ids=_WHILE_MOVED)
async def test_a_file_being_moved_is_left_alone(root, meanwhile, other):
    episode = write_file(root / "Downloads" / "Test Show" / "E01.mkv", "episode 1")
    write_file(root / "Newer" / "E01.mkv", "newer episode 1")
    for folder in ("Series", "Films"):
        (root / folder).mkdir()

    moved, answer = await meanwhile(
        move_mod, "_fast_move", media_manager.move_file(str(episode), str(root / "Series")), lambda: other(root),
    )

    assert answer == _BUSY
    assert moved["success"] is True
    assert files_left(root) == {"Series/E01.mkv": "episode 1", "Newer/E01.mkv": "newer episode 1"}


async def test_nothing_enters_a_folder_being_moved(root, meanwhile):
    write_file(root / "Downloads" / "Test Show" / "E01.mkv", "episode 1")
    late = write_file(root / "Downloads" / "E02.mkv", "episode 2")
    (root / "Series").mkdir()
    show = root / "Downloads" / "Test Show"

    async def file_then_folder():
        return (
            await media_manager.move_file(str(late), str(show)),
            await media_manager.create_folders_batch([{"parent_path": str(show), "folder_name": "S01"}]),
        )

    moved, (file_answer, folder_answer) = await meanwhile(
        move_mod, "_fast_move", media_manager.move_file(str(show), str(root / "Series")), file_then_folder,
    )

    assert moved["success"] is True
    assert file_answer == _BUSY
    assert folder_answer["results"][0]["error"] == "item_busy"
    assert not show.exists()
    assert files_left(root) == {"Series/Test Show/E01.mkv": "episode 1", "Downloads/E02.mkv": "episode 2"}


async def test_a_rename_never_takes_the_name_a_move_is_bringing(root, meanwhile):
    moved_file = write_file(root / "Downloads" / "Test Movie.mkv", "moved")
    renamed_file = write_file(root / "Movies" / "old name.mkv", "renamed")

    moved, renamed = await meanwhile(
        move_mod, "_fast_move", media_manager.move_file(str(moved_file), str(root / "Movies")),
        lambda: media_manager.apply_rename(str(renamed_file), "Test Movie.mkv"),
    )

    assert moved["success"] is True
    assert renamed == {"error": "destination_exists"}
    assert files_left(root) == {"Movies/Test Movie.mkv": "moved", "Movies/old name.mkv": "renamed"}


@pytest.mark.parametrize(("move", "refusal"), [
    (media_manager.move_file, "destination_exists"),
    (media_manager.move_file_overwrite, "item_busy"),
])
async def test_a_move_never_takes_the_name_a_rename_is_giving(root, meanwhile, move, refusal):
    moved_file = write_file(root / "Downloads" / "Test Movie.mkv", "moved")
    renamed_file = write_file(root / "Movies" / "old name.mkv", "renamed")

    renamed, moved = await meanwhile(
        rename_mod, "_fast_move", media_manager.apply_rename(str(renamed_file), "Test Movie.mkv"),
        lambda: move(str(moved_file), str(root / "Movies")),
    )

    assert renamed["success"] is True
    assert moved == {"error": refusal}
    assert files_left(root) == {"Movies/Test Movie.mkv": "renamed", "Downloads/Test Movie.mkv": "moved"}


async def test_a_file_being_renamed_is_left_alone(root, meanwhile):
    movie = write_file(root / "Movies" / "old name.mkv", "only copy")

    renamed, deleted = await meanwhile(
        rename_mod, "_fast_move", media_manager.apply_rename(str(movie), "Test Movie.mkv"),
        lambda: media_manager.delete_file(str(movie)),
    )

    assert renamed["success"] is True
    assert deleted == _BUSY
    assert files_left(root) == {"Movies/Test Movie.mkv": "only copy"}


async def test_nothing_enters_a_folder_being_deleted(root, meanwhile):
    write_file(root / "Old" / "E01.mkv", "to delete")
    late = write_file(root / "Downloads" / "E02.mkv", "only copy")

    deleted, moved = await meanwhile(
        move_mod, "_force_delete", media_manager.delete_file(str(root / "Old")),
        lambda: media_manager.move_file(str(late), str(root / "Old")),
    )

    assert deleted == {"success": True}
    assert moved == _BUSY
    assert files_left(root) == {"Downloads/E02.mkv": "only copy"}


async def test_nothing_is_merged_through_a_link_into_a_folder_being_deleted(root, meanwhile):
    write_file(root / "Old" / "E01.mkv", "to delete")
    write_file(root / "Show" / "E02.mkv", "only copy")
    link_folder(root / "Linked", root / "Old")

    deleted, merged = await meanwhile(
        move_mod, "_force_delete", media_manager.delete_file(str(root / "Old")),
        lambda: media_manager.apply_rename(str(root / "Show"), "Linked", merge=True),
    )

    assert deleted == {"success": True}
    assert merged == _BUSY
    assert files_left(root / "Show") == {"E02.mkv": "only copy"}


async def test_nothing_enters_through_a_link_inside_the_merged_folder(root, meanwhile):
    """``All/Test Show`` leads into the folder being deleted: one level below what the merge names."""
    write_file(root / "Old" / "Test Show" / "E01.mkv", "to delete")
    write_file(root / "Series" / "Test Show" / "E02.mkv", "only copy")
    (root / "All").mkdir()
    link_folder(root / "All" / "Test Show", root / "Old" / "Test Show")

    deleted, merged = await meanwhile(
        move_mod, "_force_delete", media_manager.delete_file(str(root / "Old")),
        lambda: media_manager.apply_rename(str(root / "Series"), "All", merge=True),
    )

    assert deleted == {"success": True}
    assert merged["error"] == "destination_exists_merge_failed"
    assert files_left(root / "Series") == {"Test Show/E02.mkv": "only copy"}


async def test_a_merge_still_goes_through_a_link_inside_its_own_folder(root):
    write_file(root / "Old" / "S01" / "E02.mkv", "episode 2")
    write_file(root / "New" / "Season 1" / "E01.mkv", "episode 1")
    link_folder(root / "New" / "S01", root / "New" / "Season 1")

    result = await media_manager.apply_rename(str(root / "Old"), "New", merge=True)

    assert result["merged"] is True
    assert files_left(root / "New" / "Season 1") == {"E01.mkv": "episode 1", "E02.mkv": "episode 2"}
    assert _claims._claimed == set()


async def test_files_side_by_side_do_not_wait_for_each_other(root, meanwhile):
    first = write_file(root / "Downloads" / "E01.mkv", "episode 1")
    second = write_file(root / "Downloads" / "E02.mkv", "episode 2")
    (root / "Series").mkdir()

    answers = await meanwhile(
        move_mod, "_fast_move", media_manager.move_file(str(first), str(root / "Series")),
        lambda: media_manager.move_file(str(second), str(root / "Series")),
    )

    assert [a["success"] for a in answers] == [True, True]
    assert files_left(root) == {"Series/E01.mkv": "episode 1", "Series/E02.mkv": "episode 2"}


async def test_every_operation_lets_go_even_when_it_fails(root, monkeypatch):
    movie = write_file(root / "Movies" / "Test Movie.mkv", "only copy")
    (root / "Other").mkdir()

    async def refused(*_args, **_how):
        raise OSError("disk full")

    with monkeypatch.context() as broken:
        broken.setattr(move_mod, "_fast_move", refused)
        broken.setattr(move_mod, "_force_delete", refused)
        broken.setattr(rename_mod, "_fast_move", refused)
        assert await media_manager.move_file(str(movie), str(root / "Other")) == {"error": "move_failed"}
        assert await media_manager.delete_file(str(movie)) == {"error": "delete_failed"}
        assert await media_manager.apply_rename(str(movie), "Other.mkv") == {"error": "rename_failed"}

    assert _claims._claimed == set()
    assert (await media_manager.move_file(str(movie), str(root / "Other")))["success"] is True

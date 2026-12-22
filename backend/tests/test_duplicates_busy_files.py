"""Duplicates screen and media manager on the same files: never both at once.

One operation is held half way, the other is asked for meanwhile, then both end.
"""
from __future__ import annotations

import asyncio
import threading
from pathlib import Path

import pytest
from _duplicates_bench import copy, delete
from _media_helpers import files_left, link_file, single_media_root

from services import duplicates, media_manager
from services.media_manager import _claims
from services.media_manager import move as move_mod
from services.media_manager import rename as rename_mod

# The most a test may wait for what runs side by side: it must fail, not freeze the run.
SIDE_BY_SIDE_S = 5
BUSY = {"error": "item_busy"}


@pytest.fixture
def media(monkeypatch, tmp_path) -> Path:
    media = single_media_root(monkeypatch, tmp_path)
    (media / "Elsewhere").mkdir()
    return media


@pytest.fixture(autouse=True)
def _nothing_stays_claimed():
    yield
    assert _claims._claimed == set()


async def _meanwhile(monkeypatch, module, name: str, first, other):
    """The answers of ``first``, held before its step ``name``, and of ``other``, run then."""
    step = getattr(module, name)
    reached, go_on = asyncio.Event(), asyncio.Event()

    async def held(*args, **kwargs):
        reached.set()
        await go_on.wait()
        return await step(*args, **kwargs)

    async with asyncio.timeout(SIDE_BY_SIDE_S):
        with monkeypatch.context() as patch:
            patch.setattr(module, name, held)
            task = asyncio.create_task(first)
            await reached.wait()
        answer = await other()
        go_on.set()
        return await task, answer


_AT_WORK = {
    "the copy moved": (move_mod, "_fast_move", lambda m: media_manager.move_file(
        str(m / "A" / "Test Movie.mkv"), str(m / "Elsewhere"))),
    "the version kept moved": (move_mod, "_fast_move", lambda m: media_manager.move_file(
        str(m / "B" / "Test Movie.mkv"), str(m / "Elsewhere"))),
    "the version kept replaced": (move_mod, "_fast_move", lambda m: media_manager.move_file_overwrite(
        str(m / "New" / "Test Movie.mkv"), str(m / "B"))),
    "the version kept renamed": (rename_mod, "_fast_move", lambda m: media_manager.apply_rename(
        str(m / "B" / "Test Movie.mkv"), "Test Movie (2020).mkv")),
    "the folder of the version kept deleted": (move_mod, "_force_delete", lambda m: media_manager.delete_file(
        str(m / "B"))),
}


@pytest.mark.parametrize("at_work", _AT_WORK.values(), ids=_AT_WORK)
async def test_nothing_is_deleted_while_the_media_manager_works_on_it(authed_client, media, monkeypatch, at_work):
    movie, other = copy(media, "A"), copy(media, "B")
    copy(media, "New")
    module, step, start = at_work

    done, answer = await _meanwhile(
        monkeypatch, module, step, start(media), lambda: delete(authed_client, movie, other),
    )

    assert answer == BUSY
    assert done["success"] is True
    assert "A" in files_left(media).values()


@pytest.mark.parametrize("played", [False, True])
@pytest.mark.parametrize("moved", ["original", "link"])
async def test_a_version_kept_through_a_link_is_its_original_too(authed_client, media, monkeypatch, moved, played):
    movie, original = copy(media, "A"), copy(media, "B")
    link = media / "Test Movie.mkv"
    link_file(monkeypatch, link, original, played=played)

    done, answer = await _meanwhile(
        monkeypatch, move_mod, "_fast_move",
        media_manager.move_file(str(link if moved == "link" else original), str(media / "Elsewhere")),
        lambda: delete(authed_client, movie, link),
    )

    assert answer == BUSY
    assert done["success"] is True
    assert movie.exists()


async def test_the_file_that_takes_the_place_of_the_copy_stays(authed_client, media, monkeypatch):
    """Asked for before the replacement ends, checked after it: what goes would be the new file."""
    movie, other = copy(media, "A"), copy(media, "B")
    new, check = copy(media, "New"), duplicates._why_it_stays
    loop, replaced = asyncio.get_running_loop(), threading.Event()

    def check_once_replaced(*args):
        loop.call_soon_threadsafe(go_on.set)
        replaced.wait(SIDE_BY_SIDE_S)
        return check(*args)

    move, moving, go_on = move_mod._fast_move, asyncio.Event(), asyncio.Event()

    async def held_move(*args, **kwargs):
        moving.set()
        await go_on.wait()
        await move(*args, **kwargs)

    monkeypatch.setattr(duplicates, "_why_it_stays", check_once_replaced)
    monkeypatch.setattr(move_mod, "_fast_move", held_move)
    async with asyncio.timeout(SIDE_BY_SIDE_S):
        replacement = asyncio.create_task(media_manager.move_file_overwrite(str(new), str(movie.parent)))
        replacement.add_done_callback(lambda _: replaced.set())
        await moving.wait()
        answer = await delete(authed_client, movie, other)
        go_on.set()
        await replacement

    assert answer == BUSY
    assert files_left(media) == {"A/Test Movie.mkv": "New", "B/Test Movie.mkv": "B"}


async def _ask_the_media_manager(media: Path) -> list[dict]:
    """What it may be asked of the copy, of the version kept and of its folder."""
    copy_, kept = media / "A" / "Test Movie.mkv", media / "B" / "Test Movie.mkv"
    return [
        await media_manager.delete_file(str(copy_)),
        await media_manager.delete_file(str(kept)),
        await media_manager.move_file(str(kept), str(media / "Elsewhere")),
        await media_manager.apply_rename(str(media / "B"), "Films"),
    ]


async def test_the_media_manager_waits_for_the_check(authed_client, media, monkeypatch):
    movie, other = copy(media, "A"), copy(media, "B")
    check = duplicates._why_it_stays
    checking, go_on = threading.Event(), threading.Event()

    def held_check(*args):
        checking.set()
        go_on.wait(SIDE_BY_SIDE_S)
        return check(*args)

    monkeypatch.setattr(duplicates, "_why_it_stays", held_check)
    async with asyncio.timeout(SIDE_BY_SIDE_S):
        deletion = asyncio.create_task(delete(authed_client, movie, other))
        await asyncio.to_thread(checking.wait, SIDE_BY_SIDE_S)
        answers = await _ask_the_media_manager(media)
        go_on.set()
        assert await deletion == {"success": True}

    assert answers == [BUSY] * 4
    assert files_left(media) == {"B/Test Movie.mkv": "B"}


async def test_the_media_manager_waits_for_the_deletion(authed_client, media, monkeypatch):
    movie, other = copy(media, "A"), copy(media, "B")

    done, answers = await _meanwhile(
        monkeypatch, move_mod, "_force_delete",
        delete(authed_client, movie, other), lambda: _ask_the_media_manager(media),
    )

    assert done == {"success": True}
    assert answers == [BUSY] * 4
    assert files_left(media) == {"B/Test Movie.mkv": "B"}


async def test_a_refusal_or_a_silent_disk_leaves_nothing_claimed(authed_client, media, monkeypatch):
    movie, other = copy(media, "A"), copy(media, "B", content="")
    assert await delete(authed_client, movie, other) == {"error": "no_other_copy"}

    asked = []

    def silent(*_args):
        asked.append(True)
        raise TimeoutError

    monkeypatch.setattr(duplicates, "_why_it_stays", silent)
    assert await delete(authed_client, movie, other) == {"error": "copy_not_verified"}

    assert asked
    assert await media_manager.delete_file(str(other)) == {"success": True}
    assert files_left(media) == {"A/Test Movie.mkv": "A"}


async def test_a_folder_holding_the_copy_does_not_stand_in_its_way(authed_client, media):
    """Named among the versions kept, it vouches for nothing, but another one does."""
    movie, other = copy(media, "Disc"), copy(media, "B")

    assert await delete(authed_client, movie, movie.parent, other) == {"success": True}

    assert files_left(media) == {"B/Test Movie.mkv": "B"}

"""Undoing a move or a rename touches the file it was about, never the one that
took its place since. The size and date tell them apart, as the server read them
when it was done: the page's list may be older than the file.
"""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from tests._media_helpers import single_media_root

pytestmark = pytest.mark.asyncio


@pytest.fixture
def root(monkeypatch, tmp_path) -> Path:
    root = single_media_root(monkeypatch, tmp_path)
    (root / "A").mkdir()
    (root / "B").mkdir()
    return root


def _write(path: Path, content: str, mtime: float) -> dict:
    """Writes a file and gives what tells it from another."""
    path.write_text(content)
    os.utime(path, (mtime, mtime))
    return {"size": len(content), "mtime": mtime}


def _files(root: Path) -> dict[str, str]:
    return {p.relative_to(root).as_posix(): p.read_text() for p in root.rglob("*") if p.is_file()}


def _undo_move(root: Path, expected: dict | None) -> tuple[str, dict]:
    return "move", {
        "src_path": str(root / "B" / "Film.mkv"), "dest_folder": str(root / "A"), "expected": expected,
    }


def _undo_rename(root: Path, expected: dict | None) -> tuple[str, dict]:
    item = {"old_path": str(root / "B" / "Film.mkv"), "new_name": "Old.mkv", "expected": expected}
    return "rename-batch", {"items": [item]}


def _undo_one_rename(root: Path, expected: dict | None) -> tuple[str, dict]:
    return "rename", _undo_rename(root, expected)[1]["items"][0]


async def _post(client, request: tuple[str, dict]) -> dict:
    answer = (await client.post(f"/api/media/{request[0]}", json=request[1])).json()
    return answer[0] if isinstance(answer, list) else answer


def _move(root: Path, name: str) -> tuple[str, dict]:
    return "move", {"src_path": str(root / "A" / name), "dest_folder": str(root / "B")}


def _move_over(root: Path, name: str) -> tuple[str, dict]:
    return "move-overwrite", _move(root, name)[1]


def _rename(root: Path, name: str) -> tuple[str, dict]:
    return "rename-batch", {"items": [{"old_path": str(root / "A" / name), "new_name": "New"}]}


@pytest.mark.parametrize("act", [_move, _move_over, _rename])
async def test_the_answer_tells_the_file_as_it_is_by_then(authed_client, root, act):
    written = _write(root / "A" / "Film.mkv", "film", 1000.0)

    answer = await _post(authed_client, act(root, "Film.mkv"))

    assert answer["success"] is True
    assert answer["state"] == written


@pytest.mark.parametrize("act", [_move, _move_over, _rename])
async def test_a_folder_has_nothing_to_tell_it_by(authed_client, root, act):
    (root / "A" / "Show").mkdir()

    answer = await _post(authed_client, act(root, "Show"))

    assert answer["success"] is True
    assert answer["state"] is None


@pytest.mark.parametrize("act", [_move, _move_over, _rename])
async def test_what_was_not_done_gives_nothing_to_undo(authed_client, root, act):
    answer = await _post(authed_client, act(root, "Gone.mkv"))

    assert "error" in answer
    assert "state" not in answer


@pytest.mark.parametrize("undo", [_undo_move, _undo_rename, _undo_one_rename])
@pytest.mark.parametrize(("content", "mtime"), [("another", 1000.0), ("film", 5000.0)])
async def test_the_file_that_took_the_place_stays(authed_client, root, undo, content, mtime):
    listed = _write(root / "B" / "Film.mkv", "film", 1000.0)
    _write(root / "B" / "Film.mkv", content, mtime)

    answer = await _post(authed_client, undo(root, listed))

    assert answer["error"] == "file_replaced"
    assert _files(root) == {"B/Film.mkv": content}


@pytest.mark.parametrize(("undo", "back"), [
    (_undo_move, "A/Film.mkv"), (_undo_rename, "B/Old.mkv"), (_undo_one_rename, "B/Old.mkv"),
])
@pytest.mark.parametrize("rounded", [0, 1.5])
async def test_the_file_itself_goes_back(authed_client, root, undo, back, rounded):
    listed = _write(root / "B" / "Film.mkv", "film", 1000.0)
    listed["mtime"] += rounded

    answer = await _post(authed_client, undo(root, listed))

    assert answer["success"] is True
    assert _files(root) == {back: "film"}


@pytest.mark.parametrize("undo", [_undo_move, _undo_rename, _undo_one_rename])
async def test_a_file_that_is_gone_is_said_gone(authed_client, root, undo):
    answer = await _post(authed_client, undo(root, {"size": 4, "mtime": 1000.0}))

    assert answer["error"] in {"source_not_found", "file_or_directory_not_found"}


async def test_the_others_of_the_batch_still_go_back(authed_client, root):
    kept = _write(root / "A" / "1.mkv", "one", 1000.0)
    _write(root / "A" / "2.mkv", "replaced", 9000.0)
    same = _write(root / "A" / "3.mkv", "three", 1000.0)
    items = [
        {"old_path": str(root / "A" / f"{n}.mkv"), "new_name": f"{n} old.mkv", "expected": state}
        for n, state in ((1, kept), (2, {"size": 3, "mtime": 1000.0}), (3, same))
    ]

    results = (await authed_client.post("/api/media/rename-batch", json={"items": items})).json()

    assert [r.get("error") for r in results] == [None, "file_replaced", None]
    assert _files(root) == {"A/1 old.mkv": "one", "A/2.mkv": "replaced", "A/3 old.mkv": "three"}

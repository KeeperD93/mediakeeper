"""Every route that changes media files refuses a path out of the media folders.

The functions that move or delete are replaced by a witness: should a path get
through, the test fails and no file is touched. Everything lives in a temporary
folder.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from services import media_manager
from services.media_manager import move as move_mod
from services.media_manager import rename as rename_mod
from tests._media_helpers import single_media_root, write_file

pytestmark = pytest.mark.asyncio


@pytest.fixture
def reached(monkeypatch) -> list[tuple]:
    """What the operations were about to work on, none of it carried out."""
    calls: list[tuple] = []

    async def witness(*args, **_how):
        calls.append(args)
        return True

    for module, name in (
        (move_mod, "_fast_move"), (move_mod, "_force_delete"),
        (rename_mod, "_fast_move"), (rename_mod, "_remove_emptied"),
    ):
        monkeypatch.setattr(module, name, witness)
    return calls


@pytest.fixture
def root(monkeypatch, tmp_path) -> Path:
    media = single_media_root(monkeypatch, tmp_path)
    monkeypatch.setenv("BACKUP_PATH", str(media / "backups"))
    write_file(media / "backups" / "archive.zip", "backup")
    write_file(media / "Movies" / "Test Movie.mkv", "movie")
    (media / "Series").mkdir()
    for elsewhere in ("outside", "media-next-door"):
        write_file(tmp_path / elsewhere / "Test Movie.mkv", "not a media")
    return media


def _source_and_folder(root: Path, kind: str) -> tuple[Path, Path]:
    """A file that must not be reached, and the folder it is in."""
    folder = {
        "above": root / ".." / "outside",
        "elsewhere": root.parent / "outside",
        "same beginning": root.parent / "media-next-door",
        "backups": root / "backups",
    }[kind]
    return folder / ("archive.zip" if kind == "backups" else "Test Movie.mkv"), folder


_KINDS = pytest.mark.parametrize("kind", ["above", "elsewhere", "same beginning", "backups"])


@_KINDS
@pytest.mark.parametrize("route", ["move", "move-overwrite", "move-cat", "delete", "rename"])
async def test_a_source_out_of_the_media_folders_is_refused(authed_client, root, reached, route, kind):
    source = str(_source_and_folder(root, kind)[0])
    body = {
        "move": {"src_path": source, "dest_folder": str(root / "Series")},
        "move-overwrite": {"src_path": source, "dest_folder": str(root / "Series")},
        "move-cat": {"src_path": source, "src_cat": "media", "dest_cat": "media"},
        "delete": {"path": source},
        "rename": {"old_path": source, "new_name": "renamed.mkv"},
    }[route]

    response = await authed_client.post(f"/api/media/{route}", json=body)

    assert (response.status_code, response.json()) == (200, {"error": "path_not_allowed"})
    assert reached == []


@_KINDS
@pytest.mark.parametrize("route", ["move", "move-overwrite"])
async def test_a_destination_out_of_the_media_folders_is_refused(authed_client, root, reached, route, kind):
    response = await authed_client.post(f"/api/media/{route}", json={
        "src_path": str(root / "Movies" / "Test Movie.mkv"),
        "dest_folder": str(_source_and_folder(root, kind)[1]),
    })

    assert (response.status_code, response.json()) == (200, {"error": "path_not_allowed"})
    assert reached == []


async def test_a_path_within_the_media_folders_still_gets_through(authed_client, root, reached):
    movie = root / "Movies" / "Test Movie.mkv"

    response = await authed_client.post(
        "/api/media/move", json={"src_path": str(movie), "dest_folder": str(root / "Series")},
    )

    assert response.json()["success"] is True
    assert reached == [(str(movie.resolve()), str((root / "Series").resolve() / "Test Movie.mkv"))]


async def test_the_check_hands_back_the_media_folder_as_configured(root):
    checked = media_manager._ensure_within_media_roots(f"{root}/")

    assert checked == root.resolve()

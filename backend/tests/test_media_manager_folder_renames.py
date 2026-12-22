"""Renaming a folder from its tab, on a real disk: what is left there is what counts."""
from __future__ import annotations

from pathlib import Path

import pytest

from services import media_manager

pytestmark = pytest.mark.asyncio


def _write(path: Path, content: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)
    return path


def _files(folder: Path) -> dict[str, str]:
    return {
        p.relative_to(folder).as_posix(): p.read_text()
        for p in folder.rglob("*") if p.is_file()
    }


@pytest.fixture
def media(monkeypatch, tmp_path) -> Path:
    """Two tabs, one of them holding the other."""
    media = tmp_path / "media"
    _write(media / "Downloads" / "Show" / "E01.mkv", "episode")
    monkeypatch.setattr(media_manager.categories, "_categories_cache", [
        {"key": "dl", "label": "Downloads", "path": str((media / "Downloads").resolve())},
        {"key": "all", "label": "All", "path": str(media.resolve())},
    ])
    return media


@pytest.mark.parametrize("subpath", ["", "/", ".", "Show/.."])
async def test_the_folder_of_a_tab_is_not_renamed(authed_client, media, subpath):
    r = await authed_client.post(
        "/api/media/rename-folder", json={"cat": "dl", "subpath": subpath, "new_name": "New Show"},
    )

    assert r.json() == {"error": "empty_path"}
    assert _files(media) == {"Downloads/Show/E01.mkv": "episode"}


async def test_a_folder_inside_a_tab_is_renamed(authed_client, media):
    r = await authed_client.post(
        "/api/media/rename-folder", json={"cat": "dl", "subpath": "Show", "new_name": "New Show"},
    )

    assert r.json()["success"] is True
    assert _files(media) == {"Downloads/New Show/E01.mkv": "episode"}

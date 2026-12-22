"""Shared setup helpers for the media-manager test suite.

Loaded by the media-manager tests that need a single category bound to a
fresh temp directory (previously each file carried its own copy).
"""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from services import media_manager

needs_symlinks = pytest.mark.skipif(
    os.name == "nt", reason="Windows refuses these links without a privilege",
)


def single_media_root(monkeypatch, tmp_path: Path, *, key: str = "media") -> Path:
    """Configure one media-root category bound to a fresh tmp dir, return it."""
    media_root = tmp_path / "media"
    media_root.mkdir()
    monkeypatch.setattr(
        media_manager.categories,
        "_categories_cache",
        [{"key": key, "label": "media", "path": str(media_root.resolve())}],
    )
    return media_root


def write_file(path: Path, content: str) -> Path:
    """Write a small file, its folders included."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)
    return path


def link_folder(link: Path, folder: Path) -> None:
    """Make ``link`` lead to a folder, through a junction where Windows refuses a symbolic link."""
    if os.name == "nt":
        import _winapi

        _winapi.CreateJunction(str(folder), str(link))
    else:
        link.symlink_to(folder, target_is_directory=True)


def start_again() -> None:
    """What the start of the application does of the copies cut short, seen through to the end."""
    for thread in media_manager.clear_interrupted_copies():
        thread.join(10)
        assert not thread.is_alive()


def files_left(folder: Path) -> dict[str, str]:
    """Every file under a folder, hidden ones included: what a test about losses looks at."""
    return {
        p.relative_to(folder).as_posix(): p.read_text()
        for p in folder.rglob("*") if p.is_file()
    }

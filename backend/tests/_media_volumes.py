"""Two volumes for the tests of the media manager: ``Downloads``, and the rest of the library."""
from __future__ import annotations

import errno
import os
import shutil
from pathlib import Path

import pytest

from services import media_manager
from services.media_manager import _scratch
from tests._media_helpers import single_media_root

MOVES = [media_manager.move_file, media_manager.move_file_overwrite]


@pytest.fixture
def root(monkeypatch, tmp_path) -> Path:
    monkeypatch.setattr(_scratch, "_NOTES_DIR", tmp_path / "notes")
    media = single_media_root(monkeypatch, tmp_path)
    (media / "Movies").mkdir()
    return media


@pytest.fixture
def two_volumes(monkeypatch, root) -> None:
    """``Downloads`` is on a volume of its own. The device number still says otherwise,
    as with two folders of one volume mounted apart."""
    downloads = root / "Downloads"

    def on_one_volume(call):
        def checked(src, dst):
            if (downloads in Path(src).parents) != (downloads in Path(dst).parents):
                raise OSError(errno.EXDEV, "Invalid cross-device link", str(src))
            call(src, dst)
        return checked

    for name in ("replace", "link"):
        monkeypatch.setattr(os, name, on_one_volume(getattr(os, name)))


@pytest.fixture
def during_the_copy(monkeypatch):
    """Do something once a file is copied, before the move goes on."""
    copy = shutil.copyfile

    def plan(action) -> None:
        def copy_then_act(src, dst, **options):
            copy(src, dst, **options)
            action()

        monkeypatch.setattr(shutil, "copyfile", copy_then_act)

    return plan

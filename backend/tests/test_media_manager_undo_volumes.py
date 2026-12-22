"""A move between two volumes is undone too: the file is the one the first move left there,
whatever its copy kept of its date. Two volumes are played by what Linux answers to a rename.
"""
from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest

from tests._media_helpers import files_left, needs_symlinks, write_file
from tests._media_volumes import root, two_volumes  # noqa: F401 -- fixtures

pytestmark = pytest.mark.asyncio


async def _move(client, src: Path, folder: Path, expected: dict | None = None) -> dict:
    body = {"src_path": str(src), "dest_folder": str(folder), "expected": expected}
    return (await client.post("/api/media/move", json=body)).json()


@pytest.fixture
def without_dates(monkeypatch) -> None:
    """A network share that refuses to keep them."""
    def refused(*_args, **_how):
        raise OSError("not supported")

    monkeypatch.setattr(shutil, "copystat", refused)


@pytest.mark.parametrize("dates", ["kept", "lost"])
async def test_a_file_copied_to_another_volume_goes_back(authed_client, root, two_volumes, request, dates):
    if dates == "lost":
        request.getfixturevalue("without_dates")
    movie = write_file(root / "Downloads" / "Test Movie.mkv", "only copy")
    os.utime(movie, (1_600_000_000, 1_600_000_000))

    moved = await _move(authed_client, movie, root / "Movies")
    back = await _move(authed_client, root / "Movies" / movie.name, movie.parent, moved["state"])

    assert (moved["success"], back["success"]) == (True, True)
    assert files_left(root) == {"Downloads/Test Movie.mkv": "only copy"}


async def test_the_file_that_took_the_place_of_the_copy_stays(authed_client, root, two_volumes):
    movie = write_file(root / "Downloads" / "Test Movie.mkv", "only copy")
    moved = await _move(authed_client, movie, root / "Movies")
    write_file(root / "Movies" / movie.name, "another film")

    back = await _move(authed_client, root / "Movies" / movie.name, movie.parent, moved["state"])

    assert back == {"error": "file_replaced"}
    assert files_left(root) == {"Movies/Test Movie.mkv": "another film"}


@needs_symlinks
async def test_a_link_goes_back_though_its_original_changed(authed_client, root):
    original = write_file(root / "Library" / "Test Movie.mkv", "half")
    link = root / "Movies" / "Test Movie.mkv"
    link.symlink_to(original)
    (root / "Series").mkdir()

    moved = await _move(authed_client, link, root / "Series")
    write_file(original, "the whole film")
    back = await _move(authed_client, root / "Series" / link.name, link.parent, moved["state"])

    assert back["success"] is True
    assert link.is_symlink() and link.samefile(original)

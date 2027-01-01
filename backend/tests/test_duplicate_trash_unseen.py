"""Duplicates screen: what waits in the trash is never a version, whatever the media server says of it."""
from __future__ import annotations

from pathlib import Path

import pytest
from _duplicates_bench import (
    copy,
    delete,
    link_folder,
    listed,
    media_root,
    media_server,
)

# Written out: under another name, the trashes already on the disks would be forgotten.
TRASH = ".mediakeeper-trash"
IN_TRASH = f"{TRASH}/{'0' * 32}/content"


@pytest.fixture
def media(monkeypatch, tmp_path) -> Path:
    return media_root(monkeypatch, tmp_path)


async def test_the_media_server_may_name_a_file_of_the_trash(authed_client, media, monkeypatch):
    film, trashed, other = copy(media, "A"), copy(media, IN_TRASH), copy(media, "B")
    media_server(monkeypatch, film, trashed)
    assert await listed(authed_client) == []

    media_server(monkeypatch, film, trashed, other)
    assert await listed(authed_client, "?force=true") == [[str(film), str(other)]]


async def test_the_media_server_may_write_its_paths_its_own_way(authed_client, media, monkeypatch):
    media_server(
        monkeypatch, r"\\nas\films\Test Movie.mkv", rf"\\nas\films\{TRASH}\{'0' * 32}\content\Test Movie.mkv",
    )

    assert await listed(authed_client) == []


@pytest.mark.parametrize("named", ["by its place", "through a link", "as a link that waits there"])
async def test_a_file_of_the_trash_neither_vouches_nor_goes_from_here(authed_client, media, named):
    film, trashed = copy(media, "A"), copy(media, IN_TRASH)
    if named == "through a link":
        link_folder(media / "Link", trashed.parent)
        trashed = media / "Link" / trashed.name
    elif named == "as a link that waits there":
        link_folder(trashed.parent / "Link", copy(media, "B").parent)
        trashed = trashed.parent / "Link" / trashed.name

    assert await delete(authed_client, film, trashed) == {"error": "copy_not_verified"}
    assert await delete(authed_client, trashed, film) == {"error": "path_not_allowed"}

    assert film.exists() and trashed.exists()

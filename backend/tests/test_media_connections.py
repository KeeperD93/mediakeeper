"""A copy between two disks may last for minutes: no database connection waits for the files."""
from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from fastapi.routing import iter_route_contexts

import main
from api.auth import admin_at_the_files, get_current_user
from core.database import get_db
from services.media_manager import move as move_mod
from tests._connection_pool import pooled_site
from tests._media_helpers import files_left, single_media_root, write_file

# What works on files outside the media manager.
ELSEWHERE = {"/api/duplicates/delete", "/api/duplicates/trash/restore", "/api/duplicates/trash/delete"}


@pytest.fixture
async def pool(client, monkeypatch, workspace_tmp_path):
    async with pooled_site(client, monkeypatch, workspace_tmp_path) as (pool, _session):
        yield pool


@pytest.fixture
def media(monkeypatch, tmp_path) -> Path:
    media = single_media_root(monkeypatch, tmp_path).resolve()
    (media / "Movies").mkdir()
    return media


async def test_everyone_is_served_while_files_are_copied(client, media, monkeypatch, pool):
    """More copies at once than the pool has connections: each page waited for one of them to end."""
    films = [write_file(media / "Downloads" / f"Test Movie {n}.mkv", "film") for n in range(pool.size() + pool._max_overflow + 1)]
    copying, over = [], asyncio.Event()
    move = move_mod._fast_move

    async def slow_copy(*args, **kwargs):
        copying.append(args)
        await over.wait()
        await move(*args, **kwargs)

    monkeypatch.setattr(move_mod, "_fast_move", slow_copy)
    async with asyncio.timeout(20):
        copies = asyncio.gather(*(
            client.post("/api/media/move", json={"src_path": str(film), "dest_folder": str(media / "Movies")}) for film in films
        ))
        while len(copying) < len(films):
            await asyncio.sleep(0.01)
        assert pool.checkedout() == 0
        async with asyncio.timeout(2):
            assert (await client.get("/api/auth/me")).status_code == 200
        over.set()
        answers = await copies

    assert [answer.json().get("success") for answer in answers] == [True] * len(films)
    assert len(files_left(media / "Movies")) == len(films)


def test_every_route_about_files_gives_its_connection_back():
    """A route that never asks for the database itself only held one to check who calls."""
    holding, freed = [], set()
    for route in iter_route_contexts(main.app.routes):
        if getattr(route, "dependant", None) is None or not (route.path.startswith("/api/media") or route.path in ELSEWHERE):
            continue
        asked = {sub.call for sub in route.dependant.dependencies}
        if admin_at_the_files in asked:
            freed.add(route.path)
        elif get_current_user in asked and get_db not in asked:
            holding.append(route.path)
    assert holding == []
    assert ELSEWHERE < freed

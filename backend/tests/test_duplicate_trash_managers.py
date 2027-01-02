"""The trash of the Duplicates page, as the two file managers see it: they neither show it, nor touch it, even by an
address typed by hand. A film put there without its card would be out of sight, then deleted with its neighbour."""
from __future__ import annotations

from pathlib import Path
from uuid import uuid4

import pytest
from _duplicates_bench import copy, media_root
from _trash_bench import TRASH, put_id, seen
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from core import database

REFUSED = "path_not_allowed"


@pytest.fixture
def media(monkeypatch, tmp_path, db_session) -> Path:
    monkeypatch.setattr(database, "AsyncSessionLocal", async_sessionmaker(db_session.bind, class_=AsyncSession, expire_on_commit=False))
    return media_root(monkeypatch, tmp_path).resolve()


@pytest.fixture
def trashed(media) -> Path:
    """The film that waits there."""
    entry_id = put_id(media, copy(media, "Films/Test Movie", "the film"), copy(media, "Kept"))
    copy(media, "Other", name="Other.mkv")
    return media / TRASH / entry_id / "content" / "Test Movie.mkv"


async def _open(client, path: str = "", *opened: str) -> dict:
    return (await client.get("/api/media/folder/media", params=[("path", path), *(("open", name) for name in opened)])).json()


async def test_the_new_page_shows_nothing_of_it(authed_client, media, trashed):
    told = await _open(authed_client)
    assert [one["name"] for one in told["items"]] == ["Films", "Kept", "Other"]
    assert told["others"] == []

    beside = await _open(authed_client, "Films")
    assert [one["name"] for one in beside["siblings"]] == ["Films", "Kept", "Other"]

    for path in (TRASH, trashed.parent.relative_to(media).as_posix()):
        assert await _open(authed_client, path) == {"error": REFUSED}
    together = await _open(authed_client, "", TRASH, "Other")
    assert ([one["name"] for one in together["items"]], together["unreadable"]) == (["Other.mkv"], 1)


@pytest.mark.parametrize("kind, line", [
    ("move", {"path": "{film}", "folder": "{media}/Other"}), ("move", {"path": "{media}/Other/Other.mkv", "folder": "{content}"}),
    ("extract", {"path": "{content}", "folder": "{media}"}), ("rename", {"path": "{trash}", "name": "Films 2"}),
    ("rename", {"path": "{media}/Other", "name": TRASH, "merges": True}), ("delete", {"path": "{film}"}), ("delete", {"path": "{trash}"}),
])
async def test_no_gesture_of_the_new_page_touches_it(authed_client, media, trashed, kind, line):
    places = {"film": trashed, "content": trashed.parent, "trash": media / TRASH, "media": media}
    line = {key: value.format(**places) if isinstance(value, str) else value for key, value in line.items()}
    before = seen(media)

    asked = (await authed_client.post("/api/media/gestures", json={"id": str(uuid4()), "kind": kind, "lines": [line]})).json()

    ended = (await authed_client.get(f"/api/media/gestures/{asked['id']}/lines")).json()
    assert {one["result"] for one in ended} == {REFUSED}
    assert seen(media) == before


async def test_the_previous_page_does_not_either(authed_client, media, trashed):
    before, content = seen(media), str(trashed.parent)
    film, other = str(trashed), str(media / "Other/Other.mkv")

    async def post(route: str, **body) -> dict:
        return (await authed_client.post(f"/api/media/{route}", json=body)).json()

    answers = [
        (await authed_client.get("/api/media/files/media", params={"subpath": TRASH})).json(),
        await post("move", src_path=film, dest_folder=str(media / "Other")), await post("move", src_path=other, dest_folder=content),
        await post("move-overwrite", src_path=other, dest_folder=content), await post("rename", old_path=str(media / "Other"), new_name=TRASH),
        (await post("create-folders", folders=[{"parent_path": content, "folder_name": "New"}]))["results"][0],
    ]

    assert [answer.get("error") for answer in answers] == [REFUSED] * len(answers)
    assert seen(media) == before and not (trashed.parent / "New").exists()

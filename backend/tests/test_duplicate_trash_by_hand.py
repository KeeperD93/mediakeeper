"""The trash of the Duplicates page, when somebody takes a file out of it without MediaKeeper."""
from __future__ import annotations

from pathlib import Path

import pytest
from _duplicates_bench import LONG_AGO, copy, media_root
from _trash_bench import (
    A_DAY,
    START,
    TRASH,
    URL,
    change_card,
    put_id,
    seen,
    trash,
    waiting,
)

from services import media_manager
from services.duplicate_trash import _task, _trash, empty_trash
from services.media_manager import categories

TEST_MOVIE = "Test Movie.mkv"


@pytest.fixture
def media(monkeypatch, tmp_path) -> Path:
    return media_root(monkeypatch, tmp_path).resolve()


async def ask(client, gesture: str, *entry_ids: str) -> list[dict]:
    response = await client.post(f"{URL}/{gesture}", json={"ids": entry_ids})
    assert response.status_code == 200, response.text
    return response.json()["results"]


async def told(client) -> tuple[int, int, list]:
    """What the page says was deleted, the place that gave back, and its history."""
    freed = (await client.get("/api/duplicates/history/stats")).json()
    history = (await client.get("/api/duplicates/history")).json()
    return freed["total_deleted"], freed["total_bytes_freed"], history["items"]


def _taken_back_by_hand(media: Path, name: str) -> tuple[str, Path]:
    """As the guide says, and long enough ago not to be on its way in."""
    entry_id = put_id(media, copy(media, name, "x" * 10), copy(media, "Kept"))
    film = (media / TRASH / entry_id / "content" / TEST_MOVIE).rename(media / name / "Taken back.mkv")
    change_card(media / TRASH / entry_id / "card.json", at=LONG_AGO)
    return entry_id, film


async def test_a_file_taken_back_by_hand_gives_no_place_back(authed_client, media):
    (forgotten, first), (deleted, second) = _taken_back_by_hand(media, "A"), _taken_back_by_hand(media, "B")
    assert {(entry["state"], entry["size"]) for entry in (await trash(authed_client))["items"]} == {("missing", 0)}

    assert await ask(authed_client, "forget", forgotten, forgotten) == [
        {"success": True, "name": TEST_MOVIE}, {"error": "already_done"},
    ]
    assert await ask(authed_client, "delete", deleted) == [{"error": "already_done"}]

    assert waiting(media) == [] and _trash.entries(media / TRASH) == []
    assert await told(authed_client) == (0, 0, [])
    assert first.exists() and second.exists()


async def test_to_take_a_line_off_the_list_never_deletes_a_file(authed_client, media):
    """Listed as gone, it may be back since: its disk was away, or somebody put it there again."""
    entry_id = put_id(media, copy(media, "A"))

    assert await ask(authed_client, "forget", entry_id) == [{"error": "still_in_trash"}]

    assert [entry["id"] for entry in waiting(media)] == [entry_id]
    assert await ask(authed_client, "restore", entry_id) == [{"success": True, "name": TEST_MOVIE}]


async def test_nor_is_it_counted_when_its_days_are_over(authed_client, media, db_session, monkeypatch):
    entry_id = put_id(media, copy(media, "A"), copy(media, "Kept"))
    (media / TRASH / entry_id / "content" / "Test Movie.mkv").rename(media / "Taken back.mkv")
    for folder in ("", "content"):  # as some NAS do in every folder
        copy(media, f"{TRASH}/{entry_id}/{folder}/@eaDir", name="a thumbnail")

    await media_manager.save_categories(db_session, categories._categories_cache[:])
    with monkeypatch.context() as patch:
        for day in range(31):
            patch.setattr(_task.time, "time", lambda now=START + day * A_DAY: now)
            await empty_trash(db_session)

    assert seen(media) == {"Taken back.mkv": "A", "Kept/Test Movie.mkv": "Kept"}
    assert not (media / TRASH / entry_id).exists()
    assert await told(authed_client) == (0, 0, [])

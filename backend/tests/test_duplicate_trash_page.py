"""The trash of the Duplicates page, as the page asks for it: what goes there, comes back, or leaves for good."""
from __future__ import annotations

import asyncio
import json
import threading
from pathlib import Path

import pytest
from _duplicates_bench import copy, delete, leaving, listed, media_root, media_server
from _trash_bench import (
    A_DAY,
    START,
    TRASH,
    URL,
    media_folders,
    put,
    put_id,
    seen,
    silent_disk,
    trash,
    waiting,
)
from sqlalchemy import event, select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from models.duplicate_cleanup import DoublonCleanup
from services import duplicates, media_manager
from services.duplicate_trash import (
    _folders,
    _gestures,
    _history,
    _page,
    _sweep,
    _trash,
)
from services.media_manager import _claims
from services.media_manager import move as move_mod

# The most a test may wait for what runs side by side: it must fail, not freeze the run.
SIDE_BY_SIDE_S = 5
TEST_MOVIE = "Test Movie.mkv"


@pytest.fixture
def media(monkeypatch, tmp_path) -> Path:
    return media_root(monkeypatch, tmp_path).resolve()


@pytest.fixture(autouse=True)
def _nothing_stays_claimed():
    yield
    assert _claims._claimed == set()


async def ask(client, gesture: str, *entry_ids: str) -> list[dict]:
    response = await client.post(f"{URL}/{gesture}", json={"ids": entry_ids})
    assert response.status_code == 200, response.text
    return response.json()["results"]


async def history(client) -> list[tuple]:
    items = (await client.get("/api/duplicates/history")).json()["items"]
    return [(item["action"], item["title"], item["filename"], item["size_bytes"]) for item in reversed(items)]


async def freed(client) -> tuple[int, int]:
    told = (await client.get("/api/duplicates/history/stats")).json()
    return told["total_deleted"], told["total_bytes_freed"]


async def test_a_copy_goes_to_the_trash_then_comes_back(authed_client, media, monkeypatch):
    film, other = copy(media, "A", "x" * 10), copy(media, "B")
    media_server(monkeypatch, film, other)
    assert len(await listed(authed_client)) == 1

    assert await delete(authed_client, film, other, for_good=False) == {"success": True}

    assert await listed(authed_client) == []
    told = await trash(authed_client)
    [entry] = told["items"]
    assert entry.pop("at") > 0
    assert entry == {
        "id": entry["id"], "state": "here", "title": "Test Movie", "name": TEST_MOVIE, "folder": "A", "size": 10,
        "left": 30, "counted": 0, "replaced": True, "media_folder": str(media),
    }
    assert (told["silent"], told["task"]) == ([], None)
    # Out of sight, but its place is not given back.
    assert await freed(authed_client) == (0, 0)

    assert await ask(authed_client, "restore", entry["id"]) == [{"success": True, "name": TEST_MOVIE}]

    assert film.read_text() == "x" * 10
    # The list asked anew: the one in memory was made without it.
    assert await listed(authed_client) == [[str(film), str(other)]]
    assert await history(authed_client) == [
        ("trashed", "Test Movie", TEST_MOVIE, 10), ("restored", "Test Movie", TEST_MOVIE, 10),
    ]
    assert await ask(authed_client, "restore", entry["id"]) == [{"error": "already_done"}]


async def test_only_what_left_the_disk_counts_as_freed(authed_client, media):
    for name, for_good in (("A", False), ("B", True)):
        assert await delete(authed_client, copy(media, name, "x" * 10), copy(media, "Kept"), for_good=for_good) == {"success": True}
    assert await freed(authed_client) == (1, 10)

    [entry] = (await trash(authed_client))["items"]
    assert await ask(authed_client, "delete", entry["id"]) == [{"success": True, "name": TEST_MOVIE}]

    assert await freed(authed_client) == (2, 20)
    assert seen(media) == {f"Kept/{TEST_MOVIE}": "Kept"}


async def test_every_check_of_a_deletion_comes_before_the_trash(authed_client, media):
    film, stub = copy(media, "A", "x" * 6000), copy(media, "B", "x")

    assert await delete(authed_client, film, stub, for_good=False) == {"error": "copy_not_verified"}
    assert await delete(authed_client, film, film, for_good=False) == {"error": "kept_elsewhere"}
    assert await delete(authed_client, film, copy(media, "C", "x" * 6000), audio=["eng"], for_good=False) == {"error": "language_lost"}

    assert film.exists()
    assert not (media / TRASH).exists()
    assert await history(authed_client) == []


@pytest.mark.parametrize("ids", [[], ["../A"], ["0" * 31], ["G" * 32], ["0" * 32 + "\n"], ["0" * 32] * 101])
@pytest.mark.parametrize("gesture", ["restore", "delete", "forget"])
async def test_only_what_was_listed_can_be_named(authed_client, media, gesture, ids):
    assert (await authed_client.post(f"{URL}/{gesture}", json={"ids": ids})).status_code == 422


@pytest.mark.parametrize("method, url, body", [
    ("get", URL, None),
    ("get", f"{URL}/settings", None),
    ("post", f"{URL}/restore", {"ids": ["0" * 32]}),
    ("post", f"{URL}/delete", {"ids": ["0" * 32]}),
    ("post", f"{URL}/forget", {"ids": ["0" * 32]}),
    ("put", f"{URL}/settings", {"on": False, "days": 1, "replaces": {"on": True, "days": 30}}),
])
async def test_the_trash_needs_a_sign_in(client, media, method, url, body):
    response = await client.request(method, url, json=body)
    assert response.status_code == 401


async def test_one_result_for_each_in_the_order_asked(authed_client, media):
    first, second = (put_id(media, copy(media, name)) for name in "AB")

    answers = await ask(authed_client, "restore", second, "0" * 32, first, second)

    assert answers == [
        {"success": True, "name": TEST_MOVIE}, {"error": "already_done"}, {"success": True, "name": TEST_MOVIE},
        {"error": "already_done"},
    ]


async def test_nothing_goes_back_where_the_media_manager_is_at_work(authed_client, media, monkeypatch):
    """The folder is being deleted: what would come back into it would go with it."""
    film = copy(media, "A")
    copy(media, "A", name="Other.mkv")
    entry_id = put_id(media, film)
    force_delete, reached, go_on = move_mod._force_delete, asyncio.Event(), asyncio.Event()

    async def held(path):
        reached.set()
        await go_on.wait()
        await force_delete(path)

    monkeypatch.setattr(move_mod, "_force_delete", held)
    async with asyncio.timeout(SIDE_BY_SIDE_S):
        deletion = asyncio.create_task(media_manager.delete_file(str(media / "A")))
        await reached.wait()
        assert await ask(authed_client, "restore", entry_id) == [{"error": "item_busy"}]
        go_on.set()
        assert await deletion == {"success": True}

    assert await ask(authed_client, "restore", entry_id) == [{"success": True, "name": TEST_MOVIE}]
    assert film.read_text() == "A"


async def test_two_requests_at_once_for_one_file(authed_client, media, monkeypatch):
    film = copy(media, "A")
    entry_id = put_id(media, film)
    give_back, reached, go_on = _gestures.give_back, threading.Event(), threading.Event()

    def held(*asked):
        reached.set()
        go_on.wait(SIDE_BY_SIDE_S)
        return give_back(*asked)

    monkeypatch.setattr("services.duplicate_trash._page.give_back", held)
    async with asyncio.timeout(SIDE_BY_SIDE_S):
        first = asyncio.create_task(ask(authed_client, "restore", entry_id))
        await asyncio.to_thread(reached.wait, SIDE_BY_SIDE_S)
        assert await ask(authed_client, "delete", entry_id) == [{"error": "item_busy"}]
        go_on.set()
        assert await first == [{"success": True, "name": TEST_MOVIE}]

    assert film.exists()


async def test_a_media_folder_that_does_not_answer_hides_none_of_the_others(authed_client, media, monkeypatch):
    """Nor does it pass for an empty trash, or for a file already gone."""
    mute, away = media.parent / "Mute", media.parent / "Away"
    media_folders(monkeypatch, media, mute, away)
    entry_id, out_of_reach = put_id(media, copy(media, "A"), copy(media, "Kept")), put_id(mute, copy(mute, "A"))
    away.rmdir()
    answering, released, waited = _folders.os.path.isdir, threading.Event(), []

    def isdir(path):
        if Path(path) == mute:
            waited.append(mute)
            released.wait(SIDE_BY_SIDE_S)
        return answering(path)

    def standing(folder, paths):
        if Path(folder) == mute:
            waited.append(mute)
        return paths

    monkeypatch.setattr(_folders.os.path, "isdir", isdir)
    monkeypatch.setattr(_folders, "_standing", standing)
    silent_disk(monkeypatch, _folders, mute)
    try:
        async with asyncio.timeout(SIDE_BY_SIDE_S):
            told = await trash(authed_client)
            answers = await ask(authed_client, "delete", out_of_reach, entry_id)
    finally:
        released.set()

    assert [entry["id"] for entry in told["items"]] == [entry_id]
    assert told["silent"] == [{"name": folder.name, "media_folder": str(folder)} for folder in (mute, away)]
    # Once by the list: neither for where the versions kept stand, nor by the deletion that follows.
    assert waited == [mute]
    assert answers == [{"error": "no_answer"}, {"success": True, "name": TEST_MOVIE}]


async def test_one_trash_seen_by_two_ways_is_listed_once(authed_client, media, monkeypatch):
    """A disk and the pool it belongs to: one file, one size."""
    entry_id = put_id(media, copy(media, "A"), copy(media, "B"))
    trash_of = _folders.trash_of
    media_folders(monkeypatch, media, media.parent / "Pool")
    monkeypatch.setattr(_folders, "trash_of", lambda _folder: trash_of(str(media)))

    assert [entry["id"] for entry in (await trash(authed_client))["items"]] == [entry_id]


async def test_the_page_says_when_nothing_stands_for_a_file_any_more(authed_client, media):
    film, other = copy(media, "A"), copy(media, "B", "x" * 10)
    assert await delete(authed_client, film, other, for_good=False) == {"success": True}
    assert [entry["replaced"] for entry in (await trash(authed_client))["items"]] == [True]

    for left in ("x" * 5, ""):  # a download that failed over it
        copy(media, "B", left)
        assert [entry["replaced"] for entry in (await trash(authed_client))["items"]] == [False]

    put(other)
    assert {entry["folder"]: entry["replaced"] for entry in (await trash(authed_client))["items"]} == {"A": False, "B": False}


async def test_a_version_cut_short_does_not_stand_for_a_file(authed_client, media):
    """Said to stay too, and there, but not whole: once the good one is gone, nothing stands any more."""
    film, good, stub = copy(media, "A", "x" * 6000), copy(media, "Good", "x" * 6000), copy(media, "Stub", "x")
    assert await delete(authed_client, film, good, stub, for_good=False) == {"success": True}

    good.unlink()

    assert (await trash(authed_client))["items"][0]["replaced"] is False


async def test_the_last_file_put_there_comes_first_with_the_days_it_has_left(authed_client, media, monkeypatch):
    first = put_id(media, copy(media, "First"))
    for day in range(13):
        _sweep.count_a_day(media / TRASH, 30, START + day * A_DAY)
    card = media / TRASH / first / "card.json"
    card.write_text(json.dumps({**json.loads(card.read_text()), "at": int(START)}))
    with monkeypatch.context() as patch:
        patch.setattr(_gestures.time, "time", lambda: START + 13 * A_DAY)
        put(copy(media, "Second"))

    items = (await trash(authed_client))["items"]

    assert [(entry["folder"], entry["counted"], entry["left"]) for entry in items] == [("Second", 0, 30), ("First", 12, 18)]


async def test_each_disk_is_only_asked_for_its_own_files(media, monkeypatch):
    """Where a version stands is read from its path: another disk, perhaps silent, has no say in it."""
    other = media.parent / "Other"
    media_folders(monkeypatch, media, other)
    here, there = copy(media, "A"), copy(other, "A")
    asked = []
    monkeypatch.setattr(_folders, "_vouches", lambda *question: bool(asked.append(question)) or True)
    kept = [_trash.Kept(str(path), 1, 1) for path in (here, there)]

    assert await _folders.still_there(kept, {str(media): [], str(other): []}) == (set(kept), True)

    assert sorted(asked) == sorted([(kept[0], str(media)), (kept[1], str(other))])


async def test_the_rules_count_on_every_version_they_keep(authed_client, media):
    """The best one, and another kept for its language alone: the second does not stand for the first."""
    film, best, spoken = (copy(media, name) for name in ("A", "Best", "Spoken"))
    assert await delete(authed_client, film, best, spoken, every_kept=True, for_good=False) == {"success": True}
    assert (await trash(authed_client))["items"][0]["replaced"] is True

    best.unlink()

    assert (await trash(authed_client))["items"][0]["replaced"] is False


async def test_a_slow_disk_keeps_no_connection_to_the_database(authed_client, media, monkeypatch):
    """Fifteen are shared by every page: one that waits for a disk gives its own back."""
    open_ones, held = set(), []

    def begins(session, *_):
        open_ones.add(session)

    def is_over(session):
        open_ones.discard(session)

    def watched(work):
        async def at_work(*args, **kwargs):
            held.append(len(open_ones))
            return await work(*args, **kwargs)
        return at_work

    first, second = put_id(media, copy(media, "A"), copy(media, "Kept")), put_id(media, copy(media, "B"))
    monkeypatch.setattr(_folders, "ask", watched(_folders.ask))
    monkeypatch.setattr(_page, "ask", watched(_page.ask))
    monkeypatch.setattr(duplicates, "_delete_alone", watched(duplicates._delete_alone))
    moments = {"after_begin": begins, "after_commit": is_over, "after_rollback": is_over}
    for moment, note in moments.items():
        event.listen(Session, moment, note)
    try:
        await trash(authed_client)
        await ask(authed_client, "restore", first)
        await ask(authed_client, "delete", second)
        for for_good in (False, True):
            await delete(authed_client, copy(media, "C"), copy(media, "Kept"), for_good=for_good)
    finally:
        for moment, note in moments.items():
            event.remove(Session, moment, note)

    assert len(held) >= 8 and set(held) == {0}


async def test_a_title_too_long_for_the_history_holds_nothing_back(authed_client, media):
    film, other = copy(media, "A"), copy(media, "B")

    response = await authed_client.post("/api/duplicates/delete", json={
        "for_good": False, "copies": [leaving(film, other, title="\0" + "T" * 600)],
    })

    assert response.json() == {"results": [{"success": True}]}
    assert await history(authed_client) == [("trashed", "T" * 500, TEST_MOVIE, 1)]


async def test_a_history_that_cannot_be_written_is_no_failure(authed_client, media, monkeypatch, db_session):
    first, second, other = (copy(media, name) for name in "ABC")
    real = _history.DoublonCleanup

    def refused(**values):
        monkeypatch.setattr(_history, "DoublonCleanup", real)
        raise DBAPIError("INSERT", {}, Exception("the database is away"))

    monkeypatch.setattr(_history, "DoublonCleanup", refused)

    response = await authed_client.post("/api/duplicates/delete", json={
        "for_good": False, "copies": [leaving(first, other), leaving(second, other)],
    })

    assert response.json() == {"results": [{"success": True}, {"success": True}]}
    assert len(waiting(media)) == 2
    assert [row.action for row in (await db_session.scalars(select(DoublonCleanup))).all()] == ["trashed"]

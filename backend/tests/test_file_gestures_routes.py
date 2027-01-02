"""Gestures asked by the page: done while it looks, told file by file, and taken back."""
import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from constants.file_gestures import (
    CONTENTS_CHANGED,
    DESTINATION_EXISTS,
    DONE,
    FILE_REPLACED,
    NOT_DONE,
    OPEN_STATUSES,
    Status,
)
from core import database
from models.file_gesture import FileGesture, FileGestureLine
from models.portal.audit import AdminAuditLog
from services import file_gestures
from services.file_gestures import _runner, _store
from tests._gestures_bench import tree, write
from tests._media_helpers import single_media_root

pytestmark = pytest.mark.asyncio
ROUTE = "/api/media/gestures"


@pytest.fixture
def media(monkeypatch, tmp_path, db_session) -> Path:
    monkeypatch.setattr(database, "AsyncSessionLocal", async_sessionmaker(db_session.bind, class_=AsyncSession, expire_on_commit=False))
    return single_media_root(monkeypatch, tmp_path).resolve()


async def _ask(client, kind: str, *lines: dict, **more) -> dict:
    answer = await client.post(ROUTE, json={"id": str(uuid4()), "kind": kind, "lines": list(lines), **more})
    assert answer.status_code == 200, answer.text
    return answer.json()


async def _lines(client, gesture: dict) -> list[dict]:
    return (await client.get(f"{ROUTE}/{gesture['id']}/lines")).json()


async def _undo(client, gesture: dict):
    return await client.post(f"{ROUTE}/{gesture['id']}/undo", json={"id": str(uuid4())})


async def test_files_are_renamed_told_and_put_back(authed_client, media):
    for name in ("a, b.mkv", "a, b.fr.srt", "c.mkv", "taken.mkv"):
        write(media / name)
    before = tree(media)

    told = await _ask(
        authed_client, "rename", {"path": str(media / "a, b.mkv"), "name": "New.mkv"}, {"path": str(media / "c.mkv"), "name": "taken.mkv"},
    )

    assert (told["status"], told["total"], told["done"], told["undoable"], told["by"]) == ("partial", 2, 1, 1, "admin")
    assert [(one["result"], one["beside"], one["blocker"]) for one in await _lines(authed_client, told)] == [
        (DONE, 1, None), (DESTINATION_EXISTS, 0, "taken.mkv"),
    ]
    assert tree(media).keys() == {"New.mkv", "New.fr.srt", "c.mkv", "taken.mkv"}

    undone = (await _undo(authed_client, told)).json()
    assert (undone["kind"], undone["status"], undone["undoes"], undone["undoable"]) == ("undo", "done", told["id"], 0)
    assert tree(media) == before
    again = await _undo(authed_client, told)
    assert (again.status_code, again.json()["detail"]) == (409, "nothing_to_undo")
    assert [one["is_undone"] for one in await _lines(authed_client, told)] == [True, False]


async def test_what_could_not_be_put_back_can_be_asked_again(authed_client, media):
    for name in ("a.mkv", "b.mkv"):
        write(media / name)
    told = await _ask(authed_client, "rename", *({"path": str(media / f"{one}.mkv"), "name": f"{one}2.mkv"} for one in "ab"))
    write(media / "a.mkv", "landed meanwhile")

    assert (await _undo(authed_client, told)).json()["status"] == "partial"
    assert (await authed_client.get(f"{ROUTE}/{told['id']}")).json()["undoable"] == 1
    (media / "a.mkv").unlink()
    assert (await _undo(authed_client, told)).json()["status"] == "done"
    assert tree(media).keys() == {"a.mkv", "b.mkv"}


async def test_another_file_of_that_name_is_not_taken_for_the_one_that_was_moved(authed_client, media):
    write(media / "a.mkv")
    told = await _ask(authed_client, "rename", {"path": str(media / "a.mkv"), "name": "b.mkv"})
    write(media / "b.mkv", "written over by another program")
    undone = (await _undo(authed_client, told)).json()
    assert [one["result"] for one in await _lines(authed_client, undone)] == [FILE_REPLACED]
    assert tree(media).keys() == {"b.mkv"}


async def test_folders_made_for_a_file_go_when_it_is_put_back(authed_client, media):
    for n in (1, 2):
        write(media / f"E{n}.mkv")
    told = await _ask(authed_client, "move", *({"path": str(media / f"E{n}.mkv"), "folder": str(media / "Show" / "Season 01")} for n in (1, 2)))
    assert (media / "Show" / "Season 01" / "E1.mkv").exists()
    await _undo(authed_client, told)
    assert sorted(path.name for path in media.iterdir()) == ["E1.mkv", "E2.mkv"]


async def test_nothing_is_deleted_when_the_files_are_not_those_counted(authed_client, media):
    for name in ("a.mkv", "a.fr.srt", "Old/x.mkv", "Old/x.srt", "Old/y.txt"):
        write(media / name)
    paths = [str(media / "a.mkv"), str(media / "Old")]
    counted = (await authed_client.post(f"{ROUTE}/count", json={"paths": paths})).json()
    assert (counted["files"], counted["videos"], counted["beside"], counted["folders"], counted["hidden"]) == (5, 1, 1, 1, 2)

    told = await _ask(authed_client, "delete", *({"path": path} for path in paths), expected_files=4)
    assert {one["result"] for one in await _lines(authed_client, told)} == {CONTENTS_CHANGED}
    assert len(tree(media)) == 5
    told = await _ask(authed_client, "delete", *({"path": path} for path in paths), expected_files=5)
    assert (told["status"], told["undoable"], tree(media)) == ("done", 0, {})
    assert (await _undo(authed_client, told)).status_code == 409


async def test_the_same_gesture_sent_twice_is_done_once(authed_client, media):
    write(media / "a.mkv")
    body = {"id": str(uuid4()), "kind": "rename", "lines": [{"path": str(media / "a.mkv"), "name": "b.mkv"}]}
    first, second = [(await authed_client.post(ROUTE, json=body)).json() for _ in range(2)]
    assert first == second
    assert (first["status"], len((await authed_client.get(ROUTE)).json())) == ("done", 1)


async def test_a_gesture_is_stopped_between_two_files(authed_client, media, monkeypatch):
    for n in range(4):
        write(media / f"E{n}.mkv")
    gesture_id = str(uuid4())
    real, done = _runner.do, []

    def slow(part, line):
        done.append(line)
        if len(done) == 2:
            _runner.ask_to_stop(gesture_id)
        return real(part, line)

    monkeypatch.setattr(_runner, "do", slow)
    lines = [{"path": str(media / f"E{n}.mkv"), "name": f"F{n}.mkv"} for n in range(4)]
    told = (await authed_client.post(ROUTE, json={"id": gesture_id, "kind": "rename", "lines": lines})).json()

    assert (told["status"], told["done"]) == ("stopped", 2)
    assert [one["result"] for one in await _lines(authed_client, told)] == [DONE, DONE, NOT_DONE, NOT_DONE]
    assert (await authed_client.post(f"{ROUTE}/{gesture_id}/stop")).json() == {"is_stopping": False}


async def test_a_long_gesture_is_answered_before_its_end(authed_client, media, monkeypatch):
    write(media / "a.mkv")
    monkeypatch.setattr("api.media._gestures._WAIT_S", 0.05)
    release, real = asyncio.Event(), _runner._do_claimed

    async def waits(part, line):
        await release.wait()
        return await real(part, line)

    monkeypatch.setattr(_runner, "_do_claimed", waits)
    told = await _ask(authed_client, "rename", {"path": str(media / "a.mkv"), "name": "b.mkv"})
    # On a busy machine, it may not even have begun.
    assert told["status"] in OPEN_STATUSES and told["undoable"] == 0
    assert (await _undo(authed_client, told)).json()["detail"] == "gesture_running"
    assert (await authed_client.delete(ROUTE)).json() == {"forgotten": 0}
    release.set()
    # Not by asking again and again: a busy machine makes of it more questions than the server takes in a minute.
    await asyncio.wait([work.task for work in _runner._works.values()], timeout=30)
    assert (await authed_client.get(f"{ROUTE}/{told['id']}")).json()["status"] == "done"
    assert tree(media).keys() == {"b.mkv"}


async def test_a_gesture_left_behind_by_a_stop_is_judged(authed_client, media, db_session):
    """One that had not begun is not done later, when nobody expects it any more."""
    write(media / "a.mkv")
    wanted = [file_gestures.Wanted(str(media / "a.mkv"), name="b.mkv")]
    for gesture_id in ("begun", "asked"):
        await _store.write_asked(db_session, gesture_id, "rename", wanted, user_id=None)
    await _store.take(db_session, "begun")
    lines, _ = _runner.plan_moves(wanted)
    await _store.write_lines(db_session, "begun", lines)
    (media / "a.mkv").rename(media / "b.mkv")

    await file_gestures.settle_interrupted()

    told = {one["id"]: one for one in (await authed_client.get(ROUTE)).json()}
    assert (told["begun"]["status"], told["begun"]["done"], told["begun"]["by"]) == ("interrupted", 1, None)
    assert (told["asked"]["status"], told["asked"]["done"]) == ("interrupted", 0)


async def test_who_did_what_stays_when_the_list_is_emptied(authed_client, media, db_session, admin_user):
    write(media / "a.mkv")
    await _ask(authed_client, "delete", {"path": str(media / "a.mkv")})
    assert (await authed_client.delete(ROUTE)).json() == {"forgotten": 1}
    assert await db_session.scalar(select(func.count(FileGestureLine.id))) == 0
    entry = (await db_session.execute(select(AdminAuditLog).where(AdminAuditLog.action == "files.delete"))).scalar_one()
    assert (entry.admin_user_id, entry.payload["paths"]) == (admin_user.id, [str(media / "a.mkv")])


async def test_only_the_last_gestures_are_kept(db_session, monkeypatch):
    monkeypatch.setattr(_store, "KEPT_GESTURES", 2)
    monkeypatch.setattr(_store, "KEPT_LINES", 5)
    now = datetime.now(UTC)
    for age, total in enumerate((4, 4, 1, 1)):
        db_session.add(FileGesture(
            id=f"g{age}", kind="rename", status=Status.DONE, asked_at=now - timedelta(days=age), total=total, done=total,
        ))
    await db_session.commit()
    await _store.finish(db_session, "g0", Status.DONE)
    assert set((await db_session.scalars(select(FileGesture.id))).all()) == {"g0", "g1"}


@pytest.mark.parametrize("body", [
    {"kind": "undo", "lines": [{"path": "a"}]}, {"kind": "rename", "lines": []}, {"kind": "rename", "lines": [{"path": "a", "other": 1}]},
])
async def test_what_the_page_cannot_send_is_refused(authed_client, body):
    assert (await authed_client.post(ROUTE, json={"id": str(uuid4()), **body})).status_code == 422


@pytest.mark.parametrize(("method", "path"), [
    ("POST", ""), ("GET", ""), ("DELETE", ""), ("POST", "/count"), ("GET", "/{id}"), ("GET", "/{id}/lines"),
    ("POST", "/{id}/stop"), ("POST", "/{id}/undo"),
])
async def test_only_an_administrator_touches_the_files(client, method, path):
    answer = await client.request(method, ROUTE + path.format(id=uuid4()), json={})
    assert answer.status_code == 401


@pytest.mark.parametrize("breaks", ["plan", "writing"])
async def test_a_gesture_an_error_cut_short_is_over_all_the_same(authed_client, media, monkeypatch, breaks):
    """Said to be under way for ever, it would keep every administrator from any other."""
    for name in "ab":
        write(media / f"{name}.mkv")
    wanted = [{"path": str(media / f"{name}.mkv"), "name": f"{name}2.mkv"} for name in "ab"]
    with monkeypatch.context() as patch:
        if breaks == "plan":
            def went(_):
                raise FileNotFoundError("a folder went meanwhile")
            patch.setattr(_runner, "plan_moves", went)
        else:
            real, calls = _runner._write, []

            async def write_lines(*args):
                calls.append(args)
                if len(calls) == 2:
                    raise RuntimeError("the database refused it")
                await real(*args)
            patch.setattr(_runner, "_write", write_lines)
        told = await _ask(authed_client, "rename", *wanted)

    assert told["status"] not in OPEN_STATUSES
    done = {"a.mkv", "b.mkv"} if breaks == "plan" else {"a2.mkv", "b2.mkv"}
    assert tree(media).keys() == done
    # What the disk tells is what is told, and what can be taken back.
    assert told["done"] == told["undoable"] == (0 if breaks == "plan" else 2)


async def test_a_gesture_nothing_does_any_more_is_settled_by_whoever_looks(authed_client, media, db_session, monkeypatch):
    write(media / "a.mkv")
    db_session.add(FileGesture(id="left", kind="rename", status=Status.RUNNING, asked_at=datetime.now(UTC), total=0, done=0))
    await db_session.commit()
    # Not before the start is over: a copy it cut short may still be put in its place.
    monkeypatch.setattr(_runner._start, "is_over", False, raising=False)
    assert (await authed_client.get(ROUTE)).json()[0]["status"] == Status.RUNNING
    monkeypatch.setattr(_runner._start, "is_over", True, raising=False)
    assert [(await authed_client.get(address)).json() for address in (ROUTE,)][0][0]["status"] == Status.INTERRUPTED

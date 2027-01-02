"""The media server looks at its libraries again once files went: once for all the gestures in a row, and not for nothing."""
import asyncio

import pytest

from constants import env_vars
from core.instance_role import unattended_work
from services import file_gestures
from services.file_gestures import _afterwards
from tests._gestures_bench import write
from tests.test_file_gestures_routes import _ask, _undo, media  # noqa: F401

pytestmark = pytest.mark.asyncio


@pytest.fixture
def looks(monkeypatch) -> list:
    asked = []

    async def refresh(_):
        asked.append(1)
        return {"success": True}

    monkeypatch.setattr(_afterwards, "refresh_library", refresh)
    monkeypatch.setattr(_afterwards, "_CALM_S", 0.2)
    # That of another test, whose loop is over, never ends.
    monkeypatch.setattr(_afterwards._Look, "task", None)
    return asked


async def _over() -> None:
    """Until the look that is to come, if there is one, was asked for."""
    if _afterwards._Look.task:
        await asyncio.wait([_afterwards._Look.task], timeout=30)


async def test_one_look_for_all_the_gestures_in_a_row(authed_client, media, looks, monkeypatch):  # noqa: F811
    # However slow this machine is, the calm is not over between two of them.
    monkeypatch.setattr(_afterwards, "_CALM_S", 60)
    for name in "ab":
        write(media / f"{name}.mkv")
    told = [await _ask(authed_client, "rename", {"path": str(media / f"{name}.mkv"), "name": f"{name}2.mkv"}) for name in "ab"]
    await _undo(authed_client, told[0])
    assert looks == []
    await _afterwards.look_before_leaving()
    assert looks == [1]


async def test_the_look_comes_by_itself_after_a_while(looks):
    _afterwards.look_again_soon()
    assert looks == []
    await _over()
    assert looks == [1]


async def test_nothing_is_asked_when_nothing_moved(authed_client, media, looks):  # noqa: F811
    for name in ("a.mkv", "taken.mkv"):
        write(media / name)
    await _ask(authed_client, "rename", {"path": str(media / "a.mkv"), "name": "taken.mkv"})
    assert _afterwards._Look.task is None or _afterwards._Look.task.done()
    await _over()
    assert looks == []


async def test_an_undo_that_only_gives_the_old_one_back_is_followed_by_a_look(authed_client, media, looks):  # noqa: F811
    """The new file was deleted since: the line says so, and a file came back all the same."""
    old, new = write(media / "films/a.mkv", "old"), write(media / "new/a.mkv", "new")
    line = {"path": str(new), "folder": str(old.parent), "replaces": {"size": 3, "mtime": old.stat().st_mtime}}
    told = await _ask(authed_client, "move", line)
    await _over()
    looks.clear()
    old.unlink()
    assert (await _undo(authed_client, told)).json()["status"] == "partial"
    await _over()
    assert looks == [1]


async def test_stopped_before_the_look_mediakeeper_asks_for_it_first(authed_client, media, looks, monkeypatch):  # noqa: F811
    monkeypatch.setattr(_afterwards, "_CALM_S", 60)
    await file_gestures.stop_all()
    assert looks == []
    write(media / "a.mkv")
    await _ask(authed_client, "rename", {"path": str(media / "a.mkv"), "name": "b.mkv"})
    await file_gestures.stop_all()
    assert (looks, _afterwards._Look.task) == ([1], None)


async def test_a_look_that_breaks_does_not_stop_the_rest_from_closing(monkeypatch, caplog):
    async def gone(_):
        raise ConnectionError("the database is closed")

    monkeypatch.setattr(_afterwards, "refresh_library", gone)
    _afterwards.look_again_soon()
    await file_gestures.stop_all()
    assert "the database is closed" in caplog.text


@pytest.mark.parametrize(("error", "is_told"), [("no_active_media_source", False), ("emby_http_500", True)])
async def test_only_a_look_that_failed_is_noted(monkeypatch, caplog, looks, error, is_told):
    async def refuse(_):
        return {"error": error}

    monkeypatch.setattr(_afterwards, "refresh_library", refuse)
    _afterwards.look_again_soon()
    await _over()
    assert ("was not asked" in caplog.text) is is_told


@pytest.mark.parametrize(("role", "unattended", "expected"), [("production", True, [1]), ("test", False, [1]), ("test", True, [])])
async def test_a_trial_instance_asks_nothing_by_itself(monkeypatch, looks, role, unattended, expected):
    monkeypatch.setenv(env_vars.MK_INSTANCE_ROLE, role)
    with unattended_work(unattended):
        _afterwards.look_again_soon()
    await _over()
    assert looks == expected

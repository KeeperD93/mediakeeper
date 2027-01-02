"""The published compose file names no folder for the backups: nothing about them works until the
administrator adds one. Every action says so by one code, never an internal error."""
from unittest.mock import AsyncMock, patch

import pytest

from services import path_config
from services.scheduler._scheduler import Scheduler
from services.scheduler._tasks import TASK_DEFINITIONS
from services.settings import set_setting

ARCHIVE = "mediakeeper_backup_20270101_000000.zip"
FILES = {"file": ("backup.zip", b"PK", "application/zip")}
JSON_FILES = {"file": ("settings.json", b"{}", "application/json")}


@pytest.fixture(autouse=True)
def without_a_folder(tmp_path, monkeypatch):
    """As in the container: a data folder, and nothing said of the backups."""
    monkeypatch.delenv("BACKUP_PATH", raising=False)
    monkeypatch.delenv("MEDIAKEEPER_PATH_ROOTS", raising=False)
    monkeypatch.setattr(path_config, "DATA_ROOT", tmp_path)


@pytest.mark.parametrize(("method", "route", "sent"), [
    ("GET", "info", {}),
    ("GET", "directories", {}),
    ("POST", "create", {"json": {}}),
    ("GET", f"download/{ARCHIVE}", {}),
    ("DELETE", ARCHIVE, {}),
    ("POST", "restore", {"json": {"filename": ARCHIVE}}),
    ("POST", "upload-restore", {"files": FILES}),
    ("POST", "upload-restore-json", {"files": JSON_FILES}),
    ("POST", "apply-retention", {}),
    ("POST", "set-directory", {"json": {"path": "/srv/backups"}}),
])
async def test_every_action_says_what_is_missing(authed_client, method, route, sent):
    resp = await authed_client.request(method, f"/api/backup/{route}", **sent)

    assert (resp.status_code, resp.json()) == (409, {"detail": "backup_directory_missing"})


async def test_a_folder_chosen_on_the_screen_is_enough(authed_client, db_session, tmp_path):
    await set_setting(db_session, "backup.directory", str(tmp_path / "chosen"))

    resp = await authed_client.get("/api/backup/info")

    assert resp.status_code == 200
    assert resp.json()["backup_dir"] == str(tmp_path / "chosen")


async def test_the_automatic_backup_stores_the_code(db_session, caplog):
    """The screen words it; what to add to the compose file stays in the log too."""
    scheduler = Scheduler(db_session.bind)
    with (
        patch("services.scheduler._scheduler._mark_running", AsyncMock()),
        patch("services.scheduler._scheduler._mark_done", AsyncMock()) as mark_done,
        patch("services.scheduler._scheduler.alert_outage", AsyncMock()) as alert,
    ):
        await scheduler._exec_task("backup_auto", TASK_DEFINITIONS["backup_auto"])

    assert mark_done.await_args.args[1:] == ("backup_auto", "backup_directory_missing")
    assert alert.await_args.args[2] == {"task": "backup_auto", "error": "backup_directory_missing"}
    assert "BACKUP_PATH is required" in caplog.text

"""One alert per outage, that names what is away, whatever fails for want of it: the database, Emby or
the room left on the disks.

The clock, Emby and the disks are not the real ones; the watches, the alerts, the Scheduler and the
database are.
"""
# ruff: noqa: F811 -- the channel is a fixture, imported
import asyncio
import os
import subprocess
import sys
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from constants.emby_errors import EMBY_UNREACHABLE
from models.scheduler_task import SchedulerTask, TaskStatus
from services import background_tasks, media_server_status, outage_watch
from services.background_tasks import BackgroundTaskManager
from services.backup import resolve_backup_dir
from services.media_manager import load_categories
from services.monitoring import AlertType
from services.opensubtitles import _get_local_path_roots
from services.outage_watch import (
    WATCH_INTERVAL_SEC,
    DiskWatch,
    Watch,
    watch_media_server,
)
from services.path_config import BACKUP_PATH_ENV, PATH_ROOTS_ENV
from services.scheduler import TASK_DEFINITIONS, _scheduler
from services.scheduler._scheduler import Scheduler
from tests._monitoring_channel import DAY, HOUR, MINUTE, channel  # noqa: F401 -- fixture

BACKEND_ROOT = Path(__file__).resolve().parent.parent
GIB = 1024**3
DOWN, BACK = "Database unavailable", "Database recovered"
WAIT_SECONDS = 20


@contextmanager
def disk_reads_of_the_loop() -> Iterator[list[Path]]:
    """What is looked at on a disk by the thread of the tasks, and not by one of its own."""
    read, loop = [], threading.get_ident()
    with pytest.MonkeyPatch.context() as patch:
        for name in ("resolve", "exists", "is_dir"):
            real = getattr(Path, name)

            def noted(self, *args, _real=real, **kwargs):
                if threading.get_ident() == loop:
                    read.append(self)
                return _real(self, *args, **kwargs)

            patch.setattr(Path, name, noted)
        yield read


@pytest.fixture
def emby(monkeypatch):
    """What Emby answers: a status, or an exception. Set up in the settings."""
    emby = SimpleNamespace(answers=200, asked=0)

    async def get(url, **_kwargs):
        emby.asked += 1
        assert url in ("http://emby.test/System/Info", "http://emby.test/Items")
        if isinstance(emby.answers, Exception):
            raise emby.answers
        return SimpleNamespace(status_code=emby.answers, is_success=emby.answers == 200)

    monkeypatch.setattr(media_server_status, "get_internal_client", lambda: SimpleNamespace(get=get))
    monkeypatch.setattr(media_server_status, "get_active_media_source", AsyncMock(
        return_value={"source": "emby", "url": "http://emby.test/", "api_key": "key"},
    ))
    return emby


async def _checks(channel, watch: Watch, works: bool, minutes: int) -> None:
    for _ in range(0, minutes, 5):
        await (watch.works() if works else watch.failed())
        channel.now += 5 * MINUTE


# What the channel heard last is what is true


async def test_an_outage_is_told_once_then_its_end(channel):
    database = Watch(AlertType.DB_UNAVAILABLE, AlertType.DB_RECOVERED)
    await _checks(channel, database, False, 6 * 60)
    await _checks(channel, database, True, 60)
    assert channel.titles == [DOWN, BACK]
    assert channel.about("after_failures") == ["72"]


async def test_a_short_cut_says_nothing(channel):
    database = Watch(AlertType.DB_UNAVAILABLE, AlertType.DB_RECOVERED)
    for works in (False, True) * 6:
        await _checks(channel, database, works, 5)
    assert channel.titles == []


async def test_a_second_outage_soon_after_the_first_is_told_as_well(channel):
    """Within the half hour of silence, "recovered" stayed the last word over hours of outage."""
    database = Watch(AlertType.DB_UNAVAILABLE, AlertType.DB_RECOVERED)
    await _checks(channel, database, False, 15)
    await _checks(channel, database, True, 10)
    await _checks(channel, database, False, 5 * 60)
    assert channel.titles == [DOWN, BACK, DOWN]
    await _checks(channel, database, True, 10)
    assert channel.titles == [DOWN, BACK, DOWN, BACK]


async def test_an_end_that_did_not_leave_is_sent_by_a_later_check(channel):
    database = Watch(AlertType.DB_UNAVAILABLE, AlertType.DB_RECOVERED)
    await _checks(channel, database, False, 15)
    channel.reachable = False
    await _checks(channel, database, True, 30)
    channel.reachable = True
    await _checks(channel, database, True, 60)
    assert channel.titles == [DOWN, BACK]


# Emby


async def _hours_of_emby(monkeypatch, channel, emby, engine, *answers) -> None:
    """The watch itself, an hour for each answer."""
    left = [answer for answer in answers for _ in range(HOUR // WATCH_INTERVAL_SEC)]

    async def sleep(seconds: float) -> None:
        channel.now += seconds
        if seconds == WATCH_INTERVAL_SEC:
            left.pop(0)
        if not left:
            raise asyncio.CancelledError
        emby.answers = left[0]

    monkeypatch.setattr(outage_watch.asyncio, "sleep", sleep)
    with pytest.raises(asyncio.CancelledError):
        await watch_media_server(engine)


@pytest.mark.parametrize("answer, reason", [
    (401, "refuses the API key of MediaKeeper"),
    (ConnectionError("http://emby.test refused"), "does not answer"),
    (500, "answers with an error (500)"),
])
async def test_an_outage_of_emby_is_told_with_its_reason_then_its_end(monkeypatch, channel, emby, db_session, answer, reason):
    await _hours_of_emby(monkeypatch, channel, emby, db_session.bind, 200, answer, answer, 200)
    assert channel.titles == ["Emby unavailable", "Emby recovered"]
    assert channel.about("reason") == [reason]


async def test_an_outage_that_ends_with_a_restart_has_its_end_told(monkeypatch, channel, emby, db_session):
    """To start everything again is how most of them end: the alert stayed the last word."""
    await _hours_of_emby(monkeypatch, channel, emby, db_session.bind, 401)
    await _hours_of_emby(monkeypatch, channel, emby, db_session.bind, 200)
    await _hours_of_emby(monkeypatch, channel, emby, db_session.bind, 200)
    assert channel.titles == ["Emby unavailable", "Emby recovered"]
    assert channel.about("after_failures") == []


async def test_an_outage_that_outlives_a_restart_is_told_once(monkeypatch, channel, emby, db_session):
    await _hours_of_emby(monkeypatch, channel, emby, db_session.bind, 401)
    await _hours_of_emby(monkeypatch, channel, emby, db_session.bind, 401, 200)
    assert channel.titles == ["Emby unavailable", "Emby recovered"]


async def test_an_emby_taken_off_the_settings_has_not_come_back(monkeypatch, channel, emby, db_session):
    source = media_server_status.get_active_media_source
    source.side_effect = lambda _db: source.return_value if emby.answers != "gone" else None
    await _hours_of_emby(monkeypatch, channel, emby, db_session.bind, 401, "gone", 200)
    assert channel.titles == ["Emby unavailable"]


# The tasks that fail for want of one of them


@pytest.fixture
async def tasks(db_session, monkeypatch):
    """Runs every task once, as the Scheduler does. Returns what the rows say of them."""
    db_session.add_all(SchedulerTask(key=key, label=key, enabled=True, interval_sec=DAY) for key in TASK_DEFINITIONS)
    await db_session.commit()
    ran: list[str] = []

    def noting(key):
        async def handler(_db):
            ran.append(key)
        return handler

    for key, defn in TASK_DEFINITIONS.items():
        monkeypatch.setitem(TASK_DEFINITIONS, key, {**defn, "handler": noting(key)})
    scheduler = Scheduler(db_session.bind)
    scheduler._config = {key: {"enabled": True, "interval_sec": DAY} for key in TASK_DEFINITIONS}

    async def run() -> dict[str, str | None]:
        ran.clear()
        for key in TASK_DEFINITIONS:
            await scheduler._run_task(key)
        rows = await db_session.execute(select(SchedulerTask.key, SchedulerTask.last_error, SchedulerTask.last_status))
        return {key: error for key, error, status in rows if status == TaskStatus.ERROR.value}

    return SimpleNamespace(run=run, ran=ran, scheduler=scheduler)


ASKS_EMBY = {
    "duplicates_scan", "emby_accounts_check", "emby_full_scan", "emby_recent_scan", "emby_refresh",
    "fulfill_requests", "healthcheck_scan", "subtitle_auto", "watchlist_scan",
}


@pytest.mark.parametrize("answer", [401, ConnectionError("no")])
async def test_while_emby_is_away_the_tasks_that_need_it_say_so_and_send_no_alert(channel, emby, tasks, answer):
    emby.answers = answer

    assert await tasks.run() == dict.fromkeys(ASKS_EMBY, EMBY_UNREACHABLE)

    assert set(tasks.ran) == TASK_DEFINITIONS.keys() - ASKS_EMBY
    assert channel.told == []
    # Tried again within minutes, and not at their usual hour.
    soon = tasks.scheduler._timers["emby_full_scan"] - asyncio.get_running_loop().time()
    assert soon == pytest.approx(300, abs=10)

    emby.answers = 200
    assert await tasks.run() == {}
    assert set(tasks.ran) == TASK_DEFINITIONS.keys()


async def test_a_task_that_fails_by_itself_is_told_of_when_emby_answers(channel, emby, tasks, monkeypatch):
    broken = {**TASK_DEFINITIONS["emby_full_scan"], "handler": AsyncMock(side_effect=ValueError)}
    monkeypatch.setitem(TASK_DEFINITIONS, "emby_full_scan", broken)
    assert await tasks.run() == {"emby_full_scan": "ValueError"}
    assert channel.about("task") == ["emby_full_scan"]


async def test_a_task_that_asks_emby_nothing_is_told_of_while_emby_is_away(channel, emby, tasks, monkeypatch):
    emby.answers = ConnectionError("no")
    broken = {**TASK_DEFINITIONS["backup_auto"], "handler": AsyncMock(side_effect=OSError)}
    monkeypatch.setitem(TASK_DEFINITIONS, "backup_auto", broken)
    assert (await tasks.run())["backup_auto"] == "OSError"
    assert channel.about("task") == ["backup_auto"]


async def test_without_emby_in_the_settings_every_task_runs(channel, emby, tasks):
    media_server_status.get_active_media_source.return_value = None
    assert await tasks.run() == {}
    assert set(tasks.ran) == TASK_DEFINITIONS.keys()
    assert not emby.asked


async def test_a_database_that_does_not_answer_makes_no_alert_of_its_tasks(channel, emby, tasks, monkeypatch):
    """Its watch tells of it, once: fifteen messages came for one outage."""
    nowhere = create_async_engine("sqlite+aiosqlite:///Z:/nowhere/none.sqlite")
    monkeypatch.setattr(_scheduler, "told_by_its_watch", lambda _engine, **asks: outage_watch.told_by_its_watch(nowhere, **asks))
    monkeypatch.setattr(_scheduler, "_mark_running", AsyncMock(side_effect=ConnectionRefusedError))
    await tasks.run()
    assert tasks.ran == channel.told == []


async def test_a_database_that_refuses_to_write_makes_one_alert_for_every_task(channel, emby, tasks, monkeypatch):
    """A full disk: the database answers, so its own watch says nothing."""
    monkeypatch.setattr(_scheduler, "_mark_running", AsyncMock(side_effect=OSError("no space left")))
    for _ in range(3):
        await tasks.run()
        channel.now += HOUR
    assert channel.about("task") == ["none can start, the database refuses to write"]
    assert channel.about("error") == ["OSError"]

    monkeypatch.setattr(_scheduler, "_mark_running", AsyncMock())
    await tasks.run()
    monkeypatch.setattr(_scheduler, "_mark_running", AsyncMock(side_effect=OSError("no space left")))
    await tasks.run()
    assert len(channel.told) == 2


@pytest.mark.parametrize("answer, alerts", [(ConnectionError("no"), 0), (200, 1)])
async def test_the_hourly_pass_leaves_an_emby_that_is_away_to_its_watch(channel, emby, db_session, monkeypatch, answer, alerts):
    emby.answers = answer
    monkeypatch.setattr(BackgroundTaskManager, "_library_step", AsyncMock(return_value="lookup_failed"))
    await BackgroundTaskManager(db_session.bind)._library_cache_pass()
    assert len(channel.told) == alerts


async def test_the_monitor_watches_the_database_and_the_disks(channel, db_session, monkeypatch):
    looked = AsyncMock()
    monkeypatch.setattr(background_tasks.DiskWatch, "look", looked)
    sessions = [AsyncSession] * 2 + [lambda *_, **__: AsyncSession(create_async_engine("sqlite+aiosqlite:///Z:/none/none.sqlite"))] * 4 + [AsyncSession]
    left = list(sessions)

    async def sleep(seconds: float) -> None:
        channel.now += seconds
        if seconds == WATCH_INTERVAL_SEC:
            left.pop(0)
        if not left:
            raise asyncio.CancelledError
        monkeypatch.setattr(background_tasks, "AsyncSession", left[0])

    monkeypatch.setattr(background_tasks.asyncio, "sleep", sleep)
    with pytest.raises(asyncio.CancelledError):
        await BackgroundTaskManager(db_session.bind)._periodic_health_monitor()
    assert channel.titles == [DOWN, BACK]
    assert looked.await_count == len(sessions)


# The disks


@pytest.fixture
def disks(monkeypatch, db_session, workspace_tmp_path):
    """The folder of the backups on a larger disk, unless ``same``. ``free`` in gigabytes."""
    disks = SimpleNamespace(free={"data": 100.0, "backups": 100.0}, same=False, asked=0)
    folders = {"data": workspace_tmp_path / "data", "backups": workspace_tmp_path / "backups"}

    def room_left(folder):
        disks.asked += 1
        name = folder.name
        free = disks.free[name]
        if isinstance(free, threading.Event):
            free.wait(WAIT_SECONDS)
            free = 100.0
        return None if free is None else ((100 if disks.same or name == "data" else 200) * GIB, int(free * GIB))

    monkeypatch.delenv(BACKUP_PATH_ENV, raising=False)
    monkeypatch.setattr(outage_watch, "LOG_DIR", folders["data"])
    monkeypatch.setattr(outage_watch, "resolve_backup_dir", AsyncMock(return_value=folders["backups"]))
    monkeypatch.setattr(outage_watch, "_room_left", room_left)
    disks.watch = DiskWatch(db_session.bind)
    return disks


async def _looks(channel, disks, times: int = 3) -> None:
    for _ in range(times):
        await disks.watch.look()
        channel.now += HOUR


async def test_a_disk_nearly_full_is_told_once_until_there_is_room_again(channel, disks):
    await _looks(channel, disks)
    assert channel.told == []
    disks.free["backups"] = 1.5
    await _looks(channel, disks)
    assert channel.titles == ["Disk nearly full"]
    assert (channel.about("holds"), channel.about("free")) == (["backups"], ["1.5 GB"])

    disks.free["backups"] = 2.5  # neither low nor fine: a cleanup that frees a little ends nothing
    await _looks(channel, disks)
    disks.free["backups"] = 1.5
    await _looks(channel, disks)
    assert len(channel.told) == 1

    disks.free["backups"] = 4.0
    await _looks(channel, disks)
    disks.free["backups"] = 1.0
    await _looks(channel, disks)
    assert channel.about("free") == ["1.5 GB", "1.0 GB"]


async def test_one_disk_for_the_data_and_the_backups_makes_one_alert(channel, disks):
    disks.same = True
    disks.free = {"data": 1.0, "backups": 1.0}
    await _looks(channel, disks)
    assert channel.about("holds") == ["data, backups"]


async def test_a_share_that_does_not_answer_holds_neither_the_monitor_nor_a_second_thread(channel, disks, monkeypatch):
    monkeypatch.setattr(outage_watch, "DB_TIMEOUT_SEC", 0.2)
    frozen = threading.Event()
    disks.free = {"data": 1.0, "backups": frozen}
    try:
        async with asyncio.timeout(WAIT_SECONDS / 2):
            await _looks(channel, disks)
        assert channel.about("holds") == ["data"]
        assert disks.asked == 4  # three for the data, one that still waits
    finally:
        frozen.set()
        await asyncio.wait(disks.watch._questions.values(), timeout=WAIT_SECONDS)


async def test_the_folder_of_the_backups_is_read_by_nobody_but_its_thread(channel, disks, monkeypatch, workspace_tmp_path):
    """Resolving BACKUP_PATH waits for the share it is on: every task stopped until the share was back."""
    monkeypatch.setattr(outage_watch, "resolve_backup_dir", resolve_backup_dir)
    monkeypatch.setenv(BACKUP_PATH_ENV, str(workspace_tmp_path / "backups"))
    disks.free["backups"] = 1.0
    with disk_reads_of_the_loop() as read:
        await _looks(channel, disks, times=1)
    assert channel.about("holds") == ["backups"]
    assert read == []


@pytest.mark.parametrize("ask", [resolve_backup_dir, load_categories, _get_local_path_roots])
async def test_the_tasks_ask_for_their_folders_without_holding_the_others(db_session, monkeypatch, workspace_tmp_path, ask):
    """A limit of time cuts a task that waits, never one that holds the whole program."""
    monkeypatch.setenv(BACKUP_PATH_ENV, str(workspace_tmp_path))
    monkeypatch.setenv(PATH_ROOTS_ENV, str(workspace_tmp_path))
    with disk_reads_of_the_loop() as read:
        await ask(db_session)
    # As it connects, the driver of PostgreSQL looks for its own files in the folder of the account.
    assert [path for path in read if path.is_relative_to(workspace_tmp_path)] == []


def test_a_share_that_froze_does_not_hold_the_end_of_the_program(tmp_path):
    """The container would be killed after ten seconds, the database with it."""
    program = tmp_path / "program.py"
    program.write_text(
        "import asyncio, time\nfrom pathlib import Path\nfrom services import outage_watch\n"
        "outage_watch._room_left = lambda folder: time.sleep(60)\n"
        "async def main():\n    outage_watch._ask_apart(Path('x'))\n    await asyncio.sleep(0.1)\n"
        "asyncio.run(main())\nprint('over')\n", encoding="utf-8",
    )
    ended = subprocess.run(
        [sys.executable, str(program)], cwd=BACKEND_ROOT, env={**os.environ, "PYTHONPATH": str(BACKEND_ROOT)},
        capture_output=True, text=True, timeout=50, check=False,
    )
    assert ended.stdout.strip().endswith("over"), ended.stderr


async def test_a_folder_that_is_not_there_says_nothing(channel, disks):
    disks.free = {"data": 100.0, "backups": None}
    await _looks(channel, disks)
    assert channel.told == []


def test_the_room_left_is_that_of_the_disk_of_the_folder(workspace_tmp_path):
    size, free = outage_watch._room_left(workspace_tmp_path)
    assert size > free > 0
    assert outage_watch._room_left(workspace_tmp_path / "none") is None

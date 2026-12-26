"""The scheduled backup tries again until it is complete, and each try leaves an archive: the
next one replaces it, once written, and nothing else goes with it.

The task and the archives are the real ones; only the database dump and the clock are not.
"""
import errno
import json
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import text

from api.backup._crud import create_backup_endpoint
from api.backup._schemas import BackupRequest
from services.backup import attempts, create_backup, restore_backup
from services.backup import create as backup_create
from services.backup.attempts import INCOMPLETE_ATTEMPTS_KEY
from services.scheduler import _handlers
from services.scheduler._handlers import _handler_backup
from services.settings import get_setting, set_setting
from tests._backup_archives import DATABASE_DUMP, remaining, write_archive
from tests._postgres_database import needs_postgres

DUMP_FAILS = None
START = datetime(2026, 1, 1, 12, tzinfo=timezone.utc)


@pytest.fixture
def backup_dir(workspace_tmp_path, monkeypatch) -> Path:
    monkeypatch.setenv("BACKUP_PATH", str(workspace_tmp_path))
    return Path(workspace_tmp_path)


@pytest.fixture
def bench(db_session, backup_dir, monkeypatch):
    """Runs the scheduled task, one minute after the time before."""
    minutes = 0
    dump = AsyncMock(return_value=DATABASE_DUMP)
    unreadable = AsyncMock(side_effect=ValueError("a line that cannot be read"))
    exports = backup_create._DB_EXPORTS

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return START + timedelta(minutes=minutes)

    monkeypatch.setattr(backup_create, "datetime", Clock)
    monkeypatch.setattr(backup_create, "dump_database", dump)
    monkeypatch.setattr(_handlers, "update_progress", lambda *_: None)  # kept in memory, for the screen

    async def run(*, watchlist: bool = True, database: str | None = DATABASE_DUMP, broken: tuple | None = None) -> str:
        """Returns the name of the archive written, as ``remaining`` gives it. ``broken``: the
        parts, when another one than the last fails."""
        nonlocal minutes
        minutes += 1
        dump.return_value = database
        without = (*exports[:-1], (*exports[-1][:-1], unreadable))  # the watchlist comes last
        monkeypatch.setattr(backup_create, "_DB_EXPORTS", broken or (exports if watchlist else without))
        if watchlist and database and not broken:
            await _handler_backup(db_session)
        else:
            with pytest.raises(RuntimeError, match="retention suspended"):
                await _handler_backup(db_session)
        return f"{Clock.now():%Y%m%d_%H%M%S}_auto"

    return run


@pytest.mark.asyncio
async def test_a_night_of_partial_failures_costs_no_good_backup(db_session, backup_dir, bench):
    await set_setting(db_session, "backup.retention_days", "-3")
    for day in (3, 2, 1):
        write_archive(backup_dir, f"good{day}", age_days=day)

    for _ in range(5):
        last = await bench(watchlist=False)
        assert remaining(backup_dir) == {"good1", "good2", "good3", last}
    recovered = await bench()

    assert remaining(backup_dir) == {"good1", "good2", recovered}
    assert json.loads(await get_setting(db_session, INCOMPLETE_ATTEMPTS_KEY)) == []


@needs_postgres
async def test_a_part_the_database_refuses_costs_neither_the_others_nor_the_note(db_session, backup_dir, bench, caplog):
    """PostgreSQL then refuses everything the session asks for, until it is told to start over."""
    async def refused(db):
        await db.execute(text("SELECT * FROM no_such_table"))

    second = (backup_create._DB_EXPORTS[0], (*backup_create._DB_EXPORTS[1][:-1], refused), *backup_create._DB_EXPORTS[2:])
    write_archive(backup_dir, "good", age_days=1)

    for _ in range(3):
        last = await bench(broken=second)
        assert remaining(backup_dir) == {"good", last}
    assert "Earlier tries: removed" in caplog.text
    with zipfile.ZipFile(backup_dir / f"mediakeeper_backup_{last}.zip") as archive:
        assert json.loads(archive.read("manifest.json"))["failed"] == ["preferences"]


async def test_the_dump_holds_no_connection(db_session, backup_dir, monkeypatch):
    """It can take minutes: the database restarting meanwhile would take the session with it."""
    held = []

    async def dump() -> str:
        held.append(db_session.in_transaction())
        return DATABASE_DUMP

    monkeypatch.setattr(backup_create, "dump_database", dump)
    await create_backup(db_session)

    assert held == [False]


async def test_both_ways_of_making_a_backup_say_which_one_they_made(db_session, backup_dir, bench):
    """Whatever the dates of the others say, that one stays."""
    await set_setting(db_session, "backup.retention_days", "-1")
    write_archive(backup_dir, "ahead", age_days=-400)

    scheduled = await bench()
    assert scheduled in remaining(backup_dir)
    by_hand = await create_backup_endpoint(BackupRequest(label="by_hand"), db_session, None)
    assert (backup_dir / by_hand["filename"]).exists()


async def test_the_note_of_the_tries_does_not_come_back_with_a_restore(db_session, backup_dir, bench):
    """An archive put back in the folder under the name of a former try would be taken for one."""
    await bench(watchlist=False)
    good = await bench()  # its settings were read while the try was still noted

    await restore_backup(db_session, backup_dir / f"mediakeeper_backup_{good}.zip", components={"settings": True})

    db_session.expire_all()
    assert json.loads(await get_setting(db_session, INCOMPLETE_ATTEMPTS_KEY)) == []


@pytest.mark.parametrize(("code", "is_made"), [
    (errno.EINVAL, True), (errno.ENOTSUP, True), (getattr(errno, "EREMOTEIO", 121), True), (errno.ENOSPC, False),
])
async def test_an_archive_is_on_the_disk_before_older_ones_go(db_session, backup_dir, bench, monkeypatch, code, is_made):
    """A full disk may only say so then. A share that cannot do it is no reason to have no backup."""
    await set_setting(db_session, "backup.retention_days", "-1")
    write_archive(backup_dir, "good", age_days=1)

    def answer(_descriptor):
        raise OSError(code, "no")

    monkeypatch.setattr(backup_create.os, "fsync", answer)
    if is_made:
        made = await bench()
        assert remaining(backup_dir) == {made}
        return
    with pytest.raises(OSError, match="no"):
        await bench()
    assert remaining(backup_dir) == {"good"}


@pytest.mark.asyncio
async def test_the_earlier_try_stays_until_the_next_archive_is_written(backup_dir, bench, monkeypatch):
    first = await bench(watchlist=False)
    with monkeypatch.context() as patch:
        patch.setattr(backup_create, "_write_archive", lambda *_: (_ for _ in ()).throw(OSError("disk full")))
        with pytest.raises(OSError, match="disk full"):
            await bench()

    assert remaining(backup_dir) == {first}


@pytest.mark.asyncio
async def test_the_earlier_try_stays_while_it_is_the_last_to_hold_the_database(backup_dir, bench):
    write_archive(backup_dir, "good", age_days=1)

    holds_it = await bench(watchlist=False)
    lacks_it = await bench(database=DUMP_FAILS)
    assert remaining(backup_dir) == {"good", holds_it, lacks_it}

    lacks_it_too = await bench(database=DUMP_FAILS)
    assert remaining(backup_dir) == {"good", holds_it, lacks_it_too}

    holds_it_again = await bench(watchlist=False)
    assert remaining(backup_dir) == {"good", holds_it_again}


@pytest.mark.asyncio
async def test_the_earlier_try_stays_when_the_database_is_no_longer_asked_for(db_session, backup_dir, bench):
    holds_it = await bench(watchlist=False)
    await set_setting(db_session, "backup.auto_components", '{"pg_dump": false}')

    complete = await bench()

    assert remaining(backup_dir) == {holds_it, complete}


@pytest.mark.asyncio
async def test_a_backup_made_by_hand_or_put_back_in_the_folder_is_not_an_earlier_try(
    db_session, backup_dir, bench, monkeypatch,
):
    """Incomplete, with the label and the file name of a scheduled one."""
    write_archive(backup_dir, "20251231_120000_auto", age_days=1, failed=["watchlist"])
    with monkeypatch.context() as patch:
        patch.setattr(backup_create, "dump_database", AsyncMock(return_value=DUMP_FAILS))
        assert (await create_backup(db_session, label="auto")).failed == ("pg_dump",)

    await bench(watchlist=False)
    recovered = await bench()

    assert remaining(backup_dir) == {"20251231_120000_auto", "20260101_120000_auto", recovered}


@pytest.mark.asyncio
@pytest.mark.parametrize("noted", [
    "{not json", "{}", "3", '[3, null, {"a": 1}]', '["../outside.zip", "notes.zip", "mediakeeper_backup_good.zip"]',
])
async def test_what_was_noted_never_removes_anything_else(db_session, workspace_tmp_path, monkeypatch, noted):
    """The note is a setting: a restored backup can hold anything there."""
    backup_dir = Path(workspace_tmp_path) / "backups"
    backup_dir.mkdir()
    monkeypatch.setenv("BACKUP_PATH", str(backup_dir))
    monkeypatch.setattr(backup_create, "dump_database", AsyncMock(return_value=DATABASE_DUMP))
    monkeypatch.setattr(_handlers, "update_progress", lambda *_: None)
    outside, notes = backup_dir.parent / "outside.zip", backup_dir / "notes.zip"
    for file in (outside, notes, write_archive(backup_dir, "good", age_days=1)):
        file.touch()
    await set_setting(db_session, INCOMPLETE_ATTEMPTS_KEY, noted)

    await _handler_backup(db_session)

    assert outside.exists()
    assert notes.exists()
    assert "good" in remaining(backup_dir)


@pytest.mark.asyncio
async def test_a_clean_up_that_fails_does_not_have_the_backup_made_again(backup_dir, bench, monkeypatch, caplog):
    """The task would end in error and start again every half hour, each complete archive
    pushing out one of the good ones."""
    monkeypatch.setattr("services.backup.apply_configured_retention", AsyncMock(side_effect=OSError("no answer")))

    complete = await bench()

    assert remaining(backup_dir) == {complete}
    assert "retention pass failed" in caplog.text


@pytest.mark.asyncio
async def test_trouble_with_the_earlier_tries_does_not_undo_the_backup(backup_dir, bench, monkeypatch, caplog):
    first = await bench(watchlist=False)
    monkeypatch.setattr(attempts, "delete_incomplete_backups", lambda *_: (_ for _ in ()).throw(OSError("no answer")))

    recovered = await bench()

    assert remaining(backup_dir) == {first, recovered}
    assert "could not be replaced" in caplog.text

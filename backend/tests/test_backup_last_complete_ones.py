"""The last three complete backups stay, unless the administrator unticks the box.

With "by duration", a server that stood still for longer than the period had nothing recent left: the
first backup it made took every older one with it, and only that one remained to go back to.
"""
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from services.backup import create as backup_create
from services.backup import restore_backup
from services.backup.listing import apply_retention_for_setting
from services.settings import get_setting, set_setting
from tests._backup_archives import DATABASE_DUMP, aged, remaining, write_archive

THIRTY_DAYS = 30
KEY = "backup.keep_last_complete"


def _clean_up(folder: Path, setting: int, made: Path | None = None, *, keep: bool = True) -> set[str]:
    apply_retention_for_setting(setting, folder, made, keep_last_complete=keep)
    return remaining(folder)


@pytest.mark.parametrize(("keep", "left"), [(True, {"new", "old1", "old2"}), (False, {"new"})])
def test_a_long_stop_does_not_cost_the_last_ones(tmp_path, keep, left):
    for rank in range(1, 6):
        write_archive(tmp_path, f"old{rank}", age_days=39 + rank)
    made = write_archive(tmp_path, "new")

    assert _clean_up(tmp_path, THIRTY_DAYS, made, keep=keep) == left


def test_it_holds_by_count_too(tmp_path):
    for rank in range(1, 6):
        write_archive(tmp_path, f"old{rank}", age_days=rank)

    assert _clean_up(tmp_path, -1) == {"old1", "old2", "old3"}


def test_only_one_that_lacks_nothing_and_holds_the_database_is_counted(tmp_path):
    for rank in range(1, 5):
        write_archive(tmp_path, f"whole{rank}", age_days=60 + rank)
    write_archive(tmp_path, "without_logs", age_days=50, failed=["logs"])
    write_archive(tmp_path, "partial", age_days=45, failed=["watchlist"])
    write_archive(tmp_path, "settings", age_days=44, database=False)
    made = write_archive(tmp_path, "new")

    assert _clean_up(tmp_path, THIRTY_DAYS, made) == {"new", "without_logs", "whole1"}


def test_it_hoards_nothing_where_the_database_is_not_saved(tmp_path):
    for day in range(60):
        write_archive(tmp_path, f"day{day}", age_days=day + 0.5, database=False)

    assert len(_clean_up(tmp_path, THIRTY_DAYS)) == 30


@pytest.mark.parametrize(("stored", "left"), [(None, 3), ("true", 3), ("false", 1)])
async def test_a_backup_from_the_screen_follows_the_box(
    authed_client, db_session, workspace_tmp_path, monkeypatch, stored, left,
):
    """A new installation on the folder of the former one: its backups are the only real ones."""
    monkeypatch.setenv("BACKUP_PATH", str(workspace_tmp_path))
    monkeypatch.setattr(backup_create, "dump_database", AsyncMock(return_value=DATABASE_DUMP))
    if stored:
        await set_setting(db_session, KEY, stored)
    for rank in range(5):
        write_archive(Path(workspace_tmp_path), f"2026010{rank + 1}_000000", age_days=45 - rank)

    made = (await authed_client.post("/api/backup/create", json={})).json()

    kept = remaining(Path(workspace_tmp_path))
    assert len(kept) == left
    assert made["filename"].removeprefix("mediakeeper_backup_").removesuffix(".zip") in kept
    assert made["removed"] == 6 - left


async def test_the_box_is_ticked_until_an_administrator_unticks_it(authed_client, db_session, workspace_tmp_path, monkeypatch):
    monkeypatch.setenv("BACKUP_PATH", str(workspace_tmp_path))

    async def shown() -> bool:
        return (await authed_client.get("/api/backup/info")).json()["keep_last_complete"]

    assert await shown() is True
    await authed_client.post("/api/backup/retention", json={"days": 30, "keep_last_complete": False})
    assert await shown() is False
    # A page opened before the update knows nothing of the box: it leaves it as it is.
    await authed_client.post("/api/backup/retention", json={"days": 20})
    assert await shown() is False
    await authed_client.post("/api/backup/retention", json={"days": 20, "keep_last_complete": True})
    assert await shown() is True


async def test_the_box_takes_yes_or_no_only(authed_client, db_session):
    resp = await authed_client.post("/api/backup/retention", json={"days": 7, "keep_last_complete": "false"})

    assert resp.status_code == 422
    assert not await get_setting(db_session, KEY)


async def test_a_restore_leaves_the_box_as_it_is(db_session, workspace_tmp_path, monkeypatch):
    """Unticked in the archive, it would have the next backup take what today's setting keeps."""
    monkeypatch.setenv("BACKUP_PATH", str(workspace_tmp_path))
    await set_setting(db_session, KEY, "false")
    made = await backup_create.create_backup(db_session, components={"pg_dump": False})
    await set_setting(db_session, KEY, "true")

    await restore_backup(db_session, made.path, components={"settings": True})

    db_session.expire_all()
    assert await get_setting(db_session, KEY) == "true"


def test_the_one_deleted_meanwhile_is_not_counted(tmp_path, monkeypatch):
    """By the other program (the pages and the tasks may be two): three others stay."""
    from services.backup import listing

    for rank in range(1, 6):
        write_archive(tmp_path, f"old{rank}", age_days=39 + rank)
    real_read = listing._read_archive

    def read(path):
        if path.name.endswith("old4.zip"):
            (tmp_path / "mediakeeper_backup_old2.zip").unlink()
        return real_read(path)

    monkeypatch.setattr(listing, "_read_archive", read)

    assert _clean_up(tmp_path, THIRTY_DAYS) == {"old1", "old3", "old4"}


def test_a_date_ahead_takes_no_place_among_the_three(tmp_path):
    for rank in range(3):
        aged(write_archive(tmp_path, f"ahead{rank}"), -400 - rank)
    for rank in range(1, 5):
        write_archive(tmp_path, f"old{rank}", age_days=39 + rank)
    made = write_archive(tmp_path, "new")

    assert _clean_up(tmp_path, THIRTY_DAYS, made) == {"ahead0", "ahead1", "ahead2", "new", "old1", "old2"}

"""The rows an update is tried on cover every table, and what an update loses is seen."""
import copy
import logging
import os
import subprocess
import sys
from functools import partial
from pathlib import Path

import pytest
from sqlalchemy import text

from models.base import Base
from models.portal.social import VALID_PRIVACY
from services.portal.achievements import check_all_achievements, seed_achievements
from tests._filled_database import (
    ON_PURPOSE,
    ROWS,
    fill,
    fill_what_rests,
    losses,
    snapshot,
)


def test_the_replay_asks_nobody_for_a_signing_key():
    """The guide only names ``DATABASE_URL``, and the models read a key as they load."""
    env = {name: value for name, value in os.environ.items() if name != "JWT_SECRET_KEY"}
    load = "import runpy; runpy.run_path('scripts/check_migration_drift.py'); import core.security"
    result = subprocess.run(
        [sys.executable, "-c", load], cwd=Path(__file__).resolve().parents[1], env=env,
        capture_output=True, text=True, timeout=60, check=False,
    )
    assert result.returncode == 0, result.stderr


async def test_every_table_gets_rows(db_session):
    connection = await db_session.connection()
    await connection.run_sync(fill)

    held = await connection.run_sync(snapshot)
    empty = sorted(name for name in Base.metadata.tables if not held[name])
    assert not empty, f"Add rows for {empty} to tests/_filled_database.py: updates are tried on them"
    # A renamed column would be left out without a word.
    columns = {(table, column) for table, rows in ROWS.items() for row in rows for column in row}
    columns |= {tuple(name.split(".")) for name in ON_PURPOSE}
    unknown = sorted((t, c) for t, c in columns if t not in Base.metadata.tables or c not in Base.metadata.tables[t].c)
    assert not unknown


async def test_the_rows_read_as_what_the_server_writes(db_session, caplog):
    """An image is started on them: a value nobody writes would stop its tasks. The trophies
    read what these members watched, asked for and wrote."""
    connection = await db_session.connection()
    await connection.run_sync(fill)
    await seed_achievements(db_session)

    assert all([await check_all_achievements(db_session, member) for member in (101, 105, 107)])
    assert [record.getMessage() for record in caplog.records if record.levelno >= logging.ERROR] == []
    assert {row["privacy"] for row in ROWS["user_lists"] if "privacy" in row} <= VALID_PRIVACY


async def test_what_an_update_loses_is_seen(db_session):
    connection = await db_session.connection()
    await connection.run_sync(fill)
    before = await connection.run_sync(snapshot)
    assert losses(before, before) == []

    after = copy.deepcopy(before)
    del after["news"]["101"], after["watch_parties"]
    after["chat_messages"]["105"]["content"] = "?????"
    after["users"]["200"] = {"username": "new"}
    after["scheduler_tasks"] = {}
    assert losses(before, after) == [
        "chat_messages.content: 1 rows changed, {'105': '?????'}",
        "news: 1 rows gone, ['101']",
        "watch_parties: 1 rows gone, ['101']",
    ]


async def test_a_migration_that_changes_a_value_is_seen_in_any_column(db_session):
    connection = await db_session.connection()
    await connection.run_sync(fill)
    everything = partial(snapshot, every_column=True)
    before = await connection.run_sync(everything)

    async def seen_after(statement: str) -> list[str]:
        await connection.execute(text(statement))
        return losses(before, await connection.run_sync(everything))

    assert await seen_after("UPDATE user_profiles SET level = 1 WHERE level < 1") == []  # On purpose.
    assert await seen_after("UPDATE user_lists SET privacy = 'public_readonly' WHERE id = 101") == [
        "user_lists.privacy: 1 rows changed, {'101': 'public_readonly'}",
    ]
    found = await seen_after("UPDATE user_profiles SET bio = NULL, level = 1")
    assert [line.split(",")[0] for line in found] == [
        "user_lists.privacy: 1 rows changed", "user_profiles.bio: 14 rows changed", "user_profiles.level: 12 rows changed",
    ]
    found = await seen_after("ALTER TABLE settings DROP COLUMN value")
    assert "settings.value: 1 rows changed, {'1': 'no such column any more'}" in found


@pytest.mark.parametrize("statement", [
    "DELETE FROM scheduler_tasks",
    "UPDATE scheduler_tasks SET enabled = true",
    "UPDATE user_profiles SET admin_notes = NULL",
    "UPDATE user_profiles SET is_public = true",
    "UPDATE user_lists SET is_deleted = false",
    "UPDATE media_requests SET approved_by = NULL",
    "UPDATE tickets SET status = 'open'",
    "UPDATE mk_notifications SET read = false",
])
async def test_a_migration_that_puts_a_default_back_is_seen(db_session, statement):
    """Few accounts have more than the default there: the rows written by hand all have it."""
    connection = await db_session.connection()
    await connection.run_sync(fill)
    await connection.run_sync(fill_what_rests, Base.metadata)
    everything = partial(snapshot, every_column=True)
    before = await connection.run_sync(everything)
    await connection.execute(text(statement))
    assert len(losses(before, await connection.run_sync(everything), free={"alembic_version"})) == 1


async def test_no_column_rests_once_filled(db_session):
    connection = await db_session.connection()
    await connection.run_sync(fill)
    assert await connection.run_sync(fill_what_rests, Base.metadata) != []
    assert await connection.run_sync(fill_what_rests, Base.metadata) == []

"""The rows an update is tried on cover every table, and what an update loses is seen."""
import asyncio
import copy
import logging
import os
import subprocess
import sys
from functools import partial
from pathlib import Path

import pytest
import yaml
from sqlalchemy import (
    CheckConstraint,
    Column,
    Integer,
    MetaData,
    Table,
    create_engine,
    text,
)

from models.base import Base
from models.portal.social import VALID_PRIVACY
from services.portal.achievements import check_all_achievements, seed_achievements
from tests._filled_database import (
    ADDED,
    MOVED,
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


@pytest.mark.parametrize(("statement", "code", "told"), [
    ("UPDATE users SET updated_at = updated_at", 0, "keeps its rows and their values"),
    ("UPDATE tickets SET status = 'open'", 1, "tickets.status: 1 rows changed"),
    ("DELETE FROM scheduler_tasks", 1, "scheduler_tasks: 1 rows gone"),
])
def test_the_replay_stops_on_whatever_a_migration_changes(monkeypatch, tmp_path, capsys, statement, code, told):
    """The program of the pull requests, on tables made from the models: its migrations are one statement."""
    monkeypatch.chdir(tmp_path)  # The script moves to the folder of the server.
    from scripts import check_migration_drift as replay

    on_database, database = replay._on_database, f"sqlite+aiosqlite:///{(tmp_path / 'replay.db').as_posix()}"

    def upgrade(_config, revision):
        step = {"068": Base.metadata.create_all, "head": lambda connection: connection.execute(text(statement))}[revision]
        asyncio.run(on_database(database, step))

    monkeypatch.setattr(replay, "_on_database", lambda _url, step: on_database(database, step))
    monkeypatch.setattr(replay.command, "upgrade", upgrade)
    monkeypatch.setenv("DATABASE_URL", "postgresql://127.0.0.1/none")
    assert replay.main("068") == code
    assert told in capsys.readouterr().out


def test_the_pull_requests_replay_from_the_published_version():
    workflow = yaml.safe_load((Path(__file__).resolve().parents[2] / ".github/workflows/backend.yml").read_text(encoding="utf-8"))
    command = workflow["jobs"]["migration-drift"]["steps"][-1]["run"]
    assert 'python backend/scripts/check_migration_drift.py "$published"' in command


async def test_every_table_gets_rows(db_session):
    connection = await db_session.connection()
    await connection.run_sync(fill)

    held = await connection.run_sync(snapshot)
    empty = sorted(name for name in Base.metadata.tables if not held[name])
    assert not empty, f"Add rows for {empty} to tests/_filled_database.py: updates are tried on them"
    # A renamed column would be left out without a word.
    known = {f"{table.name}.{column.name}" for table in Base.metadata.tables.values() for column in table.c}
    rows = {f"{table}.{column}" for table, rows in ROWS.items() if table not in MOVED for row in rows for column in row}
    assert sorted(((rows - MOVED.keys()) | ON_PURPOSE.keys() | ADDED.keys()) - known) == []
    # What is still there is compared as it is.
    assert sorted(MOVED.keys() & (known | Base.metadata.tables.keys())) == []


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


def test_only_what_is_said_to_move_may_go(monkeypatch):
    before = {"a": {"1": {"kept": "x", "old": "y", "away": "z"}}, "b": {"1": {"kept": "x"}}, "c": {"1": {"kept": "x"}}}
    after = {"a": {"1": {"kept": "x", "new": "y"}}, "d": {"1": {"kept": "x"}}}
    assert losses(before, after) == [
        "a.old: 1 rows changed, {'1': 'no such column any more'}",
        "a.away: 1 rows changed, {'1': 'no such column any more'}",
        "b: 1 rows gone, ['1']",
        "c: 1 rows gone, ['1']",
    ]
    for old, new in {"a.old": "new", "a.away": None, "b": "d", "c": None}.items():
        monkeypatch.setitem(MOVED, old, new)
    assert losses(before, after) == []
    # A rename written as a removal and a new column leaves the values behind.
    after["a"]["1"]["new"] = after["d"]["1"]["kept"] = "None"
    assert losses(before, after) == ["a.new: 1 rows changed, {'1': 'None'}", "d.kept: 1 rows changed, {'1': 'None'}"]


def test_only_the_lines_said_to_be_added_may_come(monkeypatch):
    before = {"a": {"1": {"text": "x\ny\n"}}}
    after = {"a": {"1": {"text": "x\nnew\ny\n"}}}
    assert losses(before, after) == ["a.text: 1 rows changed, {'1': 'x\\nnew\\ny\\n'}"]
    monkeypatch.setitem(ADDED, "a.text", ("new\n",))
    assert losses(before, after) == []
    after["a"]["1"]["text"] = "x\nnew\n"  # a line lost under cover of the one added
    assert losses(before, after) == ["a.text: 1 rows changed, {'1': 'x\\nnew\\n'}"]


async def test_a_migration_that_changes_a_value_is_seen_in_any_column(db_session):
    connection = await db_session.connection()
    await connection.run_sync(fill)
    everything = partial(snapshot, every_column=True)
    before = await connection.run_sync(everything)

    async def seen_after(statement: str) -> list[str]:
        await connection.execute(text(statement))
        return losses(before, await connection.run_sync(everything))

    assert await seen_after("UPDATE user_profiles SET level = 2 WHERE id = 101") == ["user_profiles.level: 1 rows changed, {'101': '2'}"]
    assert await seen_after("UPDATE user_profiles SET level = 1 WHERE id = 101") == []  # On purpose.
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


def test_a_number_that_only_says_yes_or_no_gets_the_other_one():
    models = MetaData()
    flag = Column("raised", Integer, CheckConstraint("raised IN (0, 1)"), server_default="1")
    Table("flags", models, Column("id", Integer, primary_key=True), flag)
    with create_engine("sqlite://").begin() as connection:
        models.create_all(connection)
        connection.execute(text("INSERT INTO flags (id) VALUES (101)"))
        assert fill_what_rests(connection, models) == ["flags.raised"]
        assert connection.scalar(text("SELECT raised FROM flags")) == 0


async def test_no_column_rests_once_filled(db_session):
    connection = await db_session.connection()
    await connection.run_sync(fill)
    assert await connection.run_sync(fill_what_rests, Base.metadata) != []
    assert await connection.run_sync(fill_what_rests, Base.metadata) == []

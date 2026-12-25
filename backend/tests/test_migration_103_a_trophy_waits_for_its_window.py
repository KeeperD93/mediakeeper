"""Migration 103: the trophies the "Trophy unlocked!" window still owes.

The database is built from the current models, which already hold the column: the round trip
downgrade → upgrade is what proves the migration adds it back. On SQLite, then on PostgreSQL.
"""
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command

from models.portal.achievement import Achievement
from models.user import User
from tests._migration_helpers import alembic_db_at, postgres_db_at
from tests._postgres_database import needs_postgres

REVISION = "103_a_trophy_waits_for_its_window"
PREVIOUS = "102_help_a_visit_is_what_counts"
COLUMN = "window_due"


@pytest.fixture(params=["sqlite", pytest.param("postgresql", marks=needs_postgres)])
def alembic_db(request, workspace_tmp_path, monkeypatch):
    """The Alembic config, and what runs a function on a connection."""
    if request.param == "postgresql":
        yield postgres_db_at(PREVIOUS)
        return
    with alembic_db_at(PREVIOUS, Path(workspace_tmp_path), monkeypatch) as (cfg, engine):
        def run(step):
            with engine.begin() as conn:
                return step(conn)
        yield cfg, run


def _columns(conn) -> dict:
    return {column["name"]: (str(column["type"]), column["nullable"]) for column in sa.inspect(conn).get_columns("user_achievements")}


def _win(trophy: str):
    """A trophy won, as the version before this one writes it."""
    statement = sa.text(
        "INSERT INTO user_achievements (user_id, achievement_id, progress, unlocked, notified) "
        "VALUES (1, :trophy, 1, TRUE, TRUE)"
    )
    return lambda conn: conn.execute(statement, {"trophy": trophy})


def _alice(conn) -> None:
    conn.execute(sa.insert(User).values(id=1, username="alice", hashed_password="x"))
    conn.execute(sa.insert(Achievement), [
        {"id": trophy, "category": "watch", "name_key": "n", "description_key": "d", "icon": "i", "condition_type": "probe"}
        for trophy in ("test_old", "test_new")
    ])


def test_the_column_goes_and_comes_back_as_the_model_describes_it(alembic_db):
    cfg, run = alembic_db
    described = run(_columns)
    command.upgrade(cfg, REVISION)  # built from the models: nothing to add
    assert run(_columns) == described

    command.downgrade(cfg, PREVIOUS)
    assert COLUMN not in run(_columns)

    command.upgrade(cfg, REVISION)
    assert run(_columns) == described


def test_no_trophy_won_before_or_during_a_step_back_waits_for_the_window(alembic_db):
    cfg, run = alembic_db
    command.upgrade(cfg, REVISION)
    command.downgrade(cfg, PREVIOUS)
    run(_alice)
    run(_win("test_old"))

    command.upgrade(cfg, REVISION)
    run(_win("test_new"))

    waiting = run(lambda conn: conn.execute(sa.text(f"SELECT {COLUMN} FROM user_achievements")).scalars().all())
    assert [bool(one) for one in waiting] == [False, False]

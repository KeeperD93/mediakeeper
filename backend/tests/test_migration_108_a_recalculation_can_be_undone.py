"""Migration 108: what everybody had before a recalculation is kept, and leaves with them.

The database is built from the current models, which already hold the table: the round trip downgrade → upgrade
is what proves the migration adds it back. On SQLite, then on PostgreSQL.
"""
from datetime import UTC, datetime
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command

from models.portal.full_recalc_undo import FullRecalcUndo
from tests._migration_helpers import alembic_db_at, postgres_db_at
from tests._postgres_database import needs_postgres

REVISION = "108_a_recalculation_can_be_undone"
PREVIOUS = "107_the_past_waits_to_be_recalculated"
TABLE = "full_recalc_undo"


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


def _described(conn) -> tuple:
    inspector = sa.inspect(conn)
    return (
        {column["name"]: (str(column["type"]), column["nullable"], column.get("autoincrement")) for column in inspector.get_columns(TABLE)},
        [(key["referred_table"], key["constrained_columns"], key["options"].get("ondelete")) for key in inspector.get_foreign_keys(TABLE)],
        inspector.get_pk_constraint(TABLE)["constrained_columns"],
    )


def test_the_table_goes_and_comes_back_as_the_model_describes_it(alembic_db):
    cfg, run = alembic_db
    described = run(_described)
    command.upgrade(cfg, REVISION)  # built from the models: nothing to add
    assert run(_described) == described

    command.downgrade(cfg, PREVIOUS)
    assert not run(lambda conn: sa.inspect(conn).has_table(TABLE))

    command.upgrade(cfg, REVISION)
    assert run(_described) == described


def test_the_line_of_a_member_leaves_with_them(alembic_db):
    cfg, run = alembic_db
    command.upgrade(cfg, REVISION)
    command.downgrade(cfg, PREVIOUS)
    command.upgrade(cfg, REVISION)

    def keep(conn):
        conn.execute(sa.text(
            "INSERT INTO users (id, username, hashed_password, is_active, must_change_password) VALUES (1, 'alice', 'x', true, false)"
        ))
        now = datetime.now(UTC)
        conn.execute(sa.insert(FullRecalcUndo).values(
            user_id=1, as_of=now, written_at=now, xp_removed=[[7, "watch_movie", "film-1:c2", 40, now.isoformat()]], xp_added=[], trophies={}, decorations={},
        ))
        return conn.scalar(sa.select(FullRecalcUndo.xp_removed))[0][2]
    assert run(keep) == "film-1:c2"

    def erase(conn):
        if conn.dialect.name == "sqlite":
            conn.exec_driver_sql("PRAGMA foreign_keys = ON")
        conn.execute(sa.text("DELETE FROM users"))
        return conn.scalar(sa.select(sa.func.count()).select_from(FullRecalcUndo))
    assert run(erase) == 0

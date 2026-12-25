"""Migration 104: the series a member follows, and what a reminder keeps of its film.

The database is built from the current models, which already hold everything: the round trip
downgrade → upgrade is what proves the migration adds it back. On SQLite, then on PostgreSQL.
"""
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command

from tests._migration_helpers import alembic_db_at, postgres_db_at
from tests._postgres_database import needs_postgres

REVISION = "104_a_member_follows_a_series"
PREVIOUS = "103_a_trophy_waits_for_its_window"
TABLES = ("series_follows", "followed_series")
ADDED = {"title", "poster_url", "is_adult", "checked_on"}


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


def _shape(conn) -> dict:
    """What the application relies on, read back from the database."""
    inspector = sa.inspect(conn)
    return {
        table: {
            "columns": {c["name"]: (str(c["type"]), c["nullable"]) for c in inspector.get_columns(table)},
            "key": inspector.get_pk_constraint(table)["constrained_columns"],
            "indexes": sorted((i["name"], tuple(i["column_names"])) for i in inspector.get_indexes(table)),
            "unique": sorted((u["name"], tuple(u["column_names"])) for u in inspector.get_unique_constraints(table)),
            "links": [(tuple(f["constrained_columns"]), f["referred_table"], f["options"].get("ondelete")) for f in inspector.get_foreign_keys(table)],
        }
        for table in (*TABLES, "release_reminders") if inspector.has_table(table)
    }


def test_the_tables_and_the_columns_go_and_come_back_as_the_models_describe_them(alembic_db):
    cfg, run = alembic_db
    described = run(_shape)
    command.upgrade(cfg, REVISION)  # built from the models: nothing to add
    assert run(_shape) == described

    command.downgrade(cfg, PREVIOUS)
    before = run(_shape)
    assert before.keys() == {"release_reminders"}
    assert not ADDED & before["release_reminders"]["columns"].keys()

    command.upgrade(cfg, REVISION)
    assert run(_shape) == described


def test_a_reminder_already_there_stays_as_it_was(alembic_db):
    cfg, run = alembic_db
    command.upgrade(cfg, REVISION)
    command.downgrade(cfg, PREVIOUS)
    for statement in (
        "INSERT INTO users (id, username, hashed_password, is_active, must_change_password) VALUES (1, 'alice', 'x', true, false)",
        "INSERT INTO release_reminders (user_id, tmdb_id, media_type) VALUES (1, 12345, 'movie')",
    ):
        run(lambda conn, statement=statement: conn.execute(sa.text(statement)))

    command.upgrade(cfg, REVISION)

    kept = "SELECT user_id, tmdb_id, media_type, title, checked_on, notified, is_adult FROM release_reminders"
    [row] = run(lambda conn: conn.execute(sa.text(kept)).all())
    assert tuple(row)[:5] == (1, 12345, "movie", None, None)
    assert (bool(row.notified), bool(row.is_adult)) == (False, False)

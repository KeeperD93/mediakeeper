"""Migration 110: what TMDB said of the titles of the lists has its table, and the lists do not move.

The database is built from the current models, which already hold the table: the round trip downgrade → upgrade
is what proves the migration adds it back. On SQLite, then on PostgreSQL.
"""
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command

from tests._migration_helpers import alembic_db_at, postgres_db_at
from tests._postgres_database import needs_postgres

REVISION = "110_the_lists_know_adult_titles"
PREVIOUS = "109_a_recalculation_can_be_undone"
TABLE = "adult_signals"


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
        {column["name"]: (str(column["type"]), column["nullable"]) for column in inspector.get_columns(TABLE)},
        [(key["name"], key["column_names"]) for key in inspector.get_unique_constraints(TABLE)],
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


def test_the_lists_keep_their_titles_both_ways(alembic_db):
    cfg, run = alembic_db

    def fill(conn):
        conn.execute(sa.text(
            "INSERT INTO users (id, username, hashed_password, is_active, must_change_password) VALUES (1, 'alice', 'x', true, false)"
        ))
        conn.execute(sa.text("INSERT INTO user_lists (id, user_id, name, privacy) VALUES (1, 1, 'Test list', 'private')"))
        conn.execute(sa.text("INSERT INTO user_list_items (id, list_id, tmdb_id, media_type) VALUES (1, 1, 603, 'movie')"))

    run(fill)
    command.upgrade(cfg, REVISION)
    command.downgrade(cfg, PREVIOUS)
    command.upgrade(cfg, REVISION)
    assert run(lambda conn: conn.execute(sa.text("SELECT list_id, tmdb_id FROM user_list_items")).all()) == [(1, 603)]

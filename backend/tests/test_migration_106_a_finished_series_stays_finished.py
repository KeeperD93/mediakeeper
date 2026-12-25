"""Migration 106: a finished series stays finished.

The database is built from the current models, which already hold everything: the round trip
downgrade → upgrade is what proves the migration adds it back. On SQLite, then on PostgreSQL.
"""
from datetime import UTC, datetime
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command

from models.portal.finished_series import FinishedSeries
from tests._migration_helpers import alembic_db_at, postgres_db_at
from tests._postgres_database import needs_postgres

REVISION = "106_a_finished_series_stays_finished"
PREVIOUS = "102_help_a_visit_is_what_counts"
TABLES = ("finished_series", "series_outlines")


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


def _described(conn) -> list[tuple]:
    inspector = sa.inspect(conn)
    return [(
        {column["name"]: (str(column["type"]), column["nullable"]) for column in inspector.get_columns(table)},
        [(one["name"], one["column_names"]) for one in inspector.get_unique_constraints(table)],
        [(key["referred_table"], key["options"].get("ondelete")) for key in inspector.get_foreign_keys(table)],
        inspector.get_pk_constraint(table)["constrained_columns"],
    ) for table in TABLES]


def test_the_tables_go_and_come_back_as_the_models_describe_them(alembic_db):
    cfg, run = alembic_db
    described = run(_described)
    command.upgrade(cfg, REVISION)  # built from the models: nothing to add
    assert run(_described) == described

    command.downgrade(cfg, PREVIOUS)
    assert not run(lambda conn: [table for table in TABLES if sa.inspect(conn).has_table(table)])

    command.upgrade(cfg, REVISION)
    assert run(_described) == described


def test_a_title_listed_before_says_nothing_of_its_picture(alembic_db):
    cfg, run = alembic_db

    def pictures(conn) -> list:
        return list(conn.scalars(sa.text("SELECT is_4k FROM library_titles")))
    command.upgrade(cfg, REVISION)
    command.downgrade(cfg, PREVIOUS)
    run(lambda conn: conn.execute(sa.text(
        "INSERT INTO library_titles (library_id, item_id, item_type, name, arrived_at, missed_readings)"
        " VALUES ('films', 'f1', 'Movie', 'Test Movie', '2026-06-01 12:00:00', 0)"
    )))
    with pytest.raises(sa.exc.DBAPIError):
        run(pictures)
    command.upgrade(cfg, REVISION)
    assert run(pictures) == [None]


def test_a_series_is_kept_once_for_a_member_and_leaves_with_them(alembic_db):
    cfg, run = alembic_db
    command.upgrade(cfg, REVISION)
    command.downgrade(cfg, PREVIOUS)
    command.upgrade(cfg, REVISION)
    run(lambda conn: conn.execute(sa.text(
        "INSERT INTO users (id, username, hashed_password, is_active, must_change_password)"
        " VALUES (1, 'alice', 'x', true, false)"
    )))

    def keep(season: int):
        run(lambda conn: conn.execute(sa.insert(FinishedSeries).values(
            user_id=1, series_key="tmdb:1", season_number=season, series_name="Test Series", plays=["a"], kept_at=datetime.now(UTC),
        )))
    keep(0)
    keep(1)
    with pytest.raises(sa.exc.IntegrityError):
        keep(0)

    def erase(conn):
        if conn.dialect.name == "sqlite":
            conn.exec_driver_sql("PRAGMA foreign_keys = ON")
        conn.execute(sa.text("DELETE FROM users"))
        return conn.scalar(sa.select(sa.func.count()).select_from(FinishedSeries))
    assert run(erase) == 0

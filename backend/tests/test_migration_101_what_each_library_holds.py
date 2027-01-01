"""Migration 101: what each library holds.

The database is built from the current models, which already hold everything: the round trip
downgrade → upgrade is what proves the migration adds it back. On SQLite, then on PostgreSQL.
"""
from datetime import UTC, datetime
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command

from models.library_title import LibraryTitle
from models.playback_stats import LibraryCache
from tests._migration_helpers import alembic_db_at, postgres_db_at
from tests._postgres_database import needs_postgres

REVISION = "101_what_each_library_holds"
PREVIOUS = "100_a_language_heard_for_certain"
ADDED = {"listed_at", "complete_readings", "quiet_readings"}
# The models already hold what a later migration adds.
LATER = {"is_4k"}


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


def _columns(conn) -> set[str]:
    return {column["name"] for column in sa.inspect(conn).get_columns("library_cache")}


def _table(conn) -> tuple:
    inspector = sa.inspect(conn)
    columns = {
        column["name"]: (str(column["type"]), column["nullable"]) for column in inspector.get_columns("library_titles")
        if column["name"] not in LATER
    }
    indexes = sorted((index["name"], index["column_names"], bool(index["unique"])) for index in inspector.get_indexes("library_titles"))
    unique = [(one["name"], one["column_names"]) for one in inspector.get_unique_constraints("library_titles")]
    return columns, indexes, unique


def test_the_table_and_the_columns_go_and_come_back_as_the_models_describe_them(alembic_db):
    cfg, run = alembic_db
    described = run(_table)
    command.upgrade(cfg, REVISION)  # built from the models: nothing to add
    assert run(_table) == described

    command.downgrade(cfg, PREVIOUS)
    assert not run(lambda conn: sa.inspect(conn).has_table("library_titles"))
    assert not ADDED & run(_columns)

    command.upgrade(cfg, REVISION)
    assert run(_table) == described
    assert run(_columns) >= ADDED


def test_a_library_already_there_is_told_from_a_new_one(alembic_db):
    cfg, run = alembic_db
    command.upgrade(cfg, REVISION)
    command.downgrade(cfg, PREVIOUS)
    run(lambda conn: conn.execute(sa.text("INSERT INTO library_cache (lib_id, name, count_movies) VALUES ('1', 'Films', 600)")))

    command.upgrade(cfg, REVISION)
    run(lambda conn: conn.execute(sa.insert(LibraryCache).values(lib_id="2", name="Series")))

    readings = run(lambda conn: conn.execute(sa.select(
        LibraryCache.name, LibraryCache.count_movies, LibraryCache.complete_readings, LibraryCache.quiet_readings, LibraryCache.listed_at,
    ).order_by(LibraryCache.name)).all())
    assert [tuple(row) for row in readings] == [("Films", 600, None, 0, None), ("Series", 0, 0, 0, None)]


def test_a_title_is_listed_once_in_a_library_but_for_those_whose_id_was_given_away(alembic_db):
    cfg, run = alembic_db
    command.upgrade(cfg, REVISION)
    command.downgrade(cfg, PREVIOUS)
    command.upgrade(cfg, REVISION)

    def add(library_id, item_id):
        run(lambda conn: conn.execute(sa.insert(LibraryTitle).values(
            library_id=library_id, item_id=item_id, item_type="Movie", name="Test Movie", arrived_at=datetime.now(UTC),
        )))
    for row in (("1", "f1"), ("2", "f1"), ("1", None), ("1", None)):
        add(*row)
    with pytest.raises(sa.exc.IntegrityError):
        add("1", "f1")

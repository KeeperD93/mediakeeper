"""Migration 088: the table of the titles marked as adult by hand.

Bootstraps a fresh SQLite DB from the current metadata — which already holds the
table — drops it to get back to the state before the migration, then runs the
upgrade, its downgrade and the upgrade again.
"""
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command

from models.portal.adult_mark import AdultMark
from tests._migration_helpers import alembic_db_at

REVISION = "088_a_title_can_be_marked_adult_by_hand"
PREVIOUS = "086_an_event_remembers_the_start_it_announced"
TABLE = "adult_marks"


@pytest.fixture
def alembic_db(workspace_tmp_path, monkeypatch):
    with alembic_db_at(PREVIOUS, Path(workspace_tmp_path), monkeypatch) as (cfg, engine):
        with engine.begin() as conn:
            conn.execute(sa.text(f"DROP TABLE {TABLE}"))
        yield cfg, engine


def _tables(engine) -> set[str]:
    return set(sa.inspect(engine).get_table_names())


def _shape(engine) -> dict:
    """What the application relies on, read back from the database."""
    engine.dispose()  # a pooled connection may still see the schema of before
    inspector = sa.inspect(engine)
    return {
        "columns": {
            c["name"]: (str(c["type"]), c["nullable"]) for c in inspector.get_columns(TABLE)
        },
        "indexes": {(i["name"], tuple(i["column_names"])) for i in inspector.get_indexes(TABLE)},
        "unique": {tuple(u["column_names"]) for u in inspector.get_unique_constraints(TABLE)},
        "links": {
            (tuple(f["constrained_columns"]), f["referred_table"], f["options"].get("ondelete"))
            for f in inspector.get_foreign_keys(TABLE)
        },
    }


def test_upgrade_builds_the_table_the_model_describes(workspace_tmp_path, monkeypatch):
    with alembic_db_at(PREVIOUS, Path(workspace_tmp_path), monkeypatch) as (cfg, engine):
        from_the_model = _shape(engine)
        with engine.begin() as conn:
            conn.execute(sa.text(f"DROP TABLE {TABLE}"))
        assert TABLE not in _tables(engine)

        command.upgrade(cfg, REVISION)

        assert _shape(engine) == from_the_model
        assert set(from_the_model["columns"]) == set(AdultMark.__table__.columns.keys())


def test_a_title_holds_one_row_and_its_twin_number_another(alembic_db):
    cfg, engine = alembic_db
    command.upgrade(cfg, REVISION)
    insert = sa.text(
        f"INSERT INTO {TABLE} (tmdb_id, media_type, title, created_at) "
        "VALUES (1, :kind, 'Test Movie', '2026-01-01')"
    )

    with engine.begin() as conn:
        conn.execute(insert, {"kind": "movie"})
        conn.execute(insert, {"kind": "tv"})
    with pytest.raises(sa.exc.IntegrityError), engine.begin() as conn:
        conn.execute(insert, {"kind": "movie"})

    with engine.begin() as conn:
        statuses = conn.execute(sa.text(f"SELECT status FROM {TABLE}")).scalars().all()
    assert statuses == ["pending", "pending"]


def test_downgrade_drops_the_table_and_upgrade_brings_it_back(alembic_db):
    cfg, engine = alembic_db
    command.upgrade(cfg, REVISION)
    assert TABLE in _tables(engine)

    command.downgrade(cfg, PREVIOUS)
    assert TABLE not in _tables(engine)

    command.upgrade(cfg, REVISION)
    assert TABLE in _tables(engine)

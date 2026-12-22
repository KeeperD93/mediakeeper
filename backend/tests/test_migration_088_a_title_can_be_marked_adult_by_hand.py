"""Migration 088: the titles marked as adult by hand, and who reported them.

Bootstraps a fresh SQLite DB from the current metadata — which already holds both
tables — drops them to get back to the state before the migration, then runs the
upgrade, its downgrade and the upgrade again.
"""
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command

from models.portal.adult_mark import AdultMark, AdultMarkReport
from tests._migration_helpers import alembic_db_at

REVISION = "088_a_title_can_be_marked_adult_by_hand"
PREVIOUS = "086_an_event_remembers_the_start_it_announced"
TITLES = "adult_marks"
REPORTS = "adult_mark_reports"
TABLES = {TITLES, REPORTS}


def _drop(engine) -> None:
    with engine.begin() as conn:
        for table in (REPORTS, TITLES):
            conn.execute(sa.text(f"DROP TABLE {table}"))


@pytest.fixture
def alembic_db(workspace_tmp_path, monkeypatch):
    with alembic_db_at(PREVIOUS, Path(workspace_tmp_path), monkeypatch) as (cfg, engine):
        _drop(engine)
        yield cfg, engine


def _present(engine) -> set[str]:
    return TABLES & set(sa.inspect(engine).get_table_names())


def _shape(engine, table: str) -> dict:
    """What the application relies on, read back from the database."""
    engine.dispose()  # a pooled connection may still see the schema of before
    inspector = sa.inspect(engine)
    return {
        "columns": {
            c["name"]: (str(c["type"]), c["nullable"]) for c in inspector.get_columns(table)
        },
        "indexes": {(i["name"], tuple(i["column_names"])) for i in inspector.get_indexes(table)},
        "unique": {tuple(u["column_names"]) for u in inspector.get_unique_constraints(table)},
        "links": {
            (tuple(f["constrained_columns"]), f["referred_table"], f["options"].get("ondelete"))
            for f in inspector.get_foreign_keys(table)
        },
    }


@pytest.mark.parametrize("model", [AdultMark, AdultMarkReport])
def test_upgrade_builds_the_tables_the_models_describe(workspace_tmp_path, monkeypatch, model):
    with alembic_db_at(PREVIOUS, Path(workspace_tmp_path), monkeypatch) as (cfg, engine):
        table = model.__tablename__
        from_the_model = _shape(engine, table)
        _drop(engine)
        assert _present(engine) == set()

        command.upgrade(cfg, REVISION)

        assert _shape(engine, table) == from_the_model
        assert set(from_the_model["columns"]) == set(model.__table__.columns.keys())


def test_a_title_holds_one_row_and_its_twin_number_another(alembic_db):
    cfg, engine = alembic_db
    command.upgrade(cfg, REVISION)
    insert = sa.text(
        f"INSERT INTO {TITLES} (tmdb_id, media_type, title, created_at) "
        "VALUES (1, :kind, 'Test Movie', '2026-01-01')"
    )

    with engine.begin() as conn:
        conn.execute(insert, {"kind": "movie"})
        conn.execute(insert, {"kind": "tv"})
    with pytest.raises(sa.exc.IntegrityError), engine.begin() as conn:
        conn.execute(insert, {"kind": "movie"})

    with engine.begin() as conn:
        statuses = conn.execute(sa.text(f"SELECT status FROM {TITLES}")).scalars().all()
    assert statuses == ["pending", "pending"]


def test_a_member_signs_a_title_once(alembic_db):
    cfg, engine = alembic_db
    command.upgrade(cfg, REVISION)
    sign = sa.text(f"INSERT INTO {REPORTS} (mark_id, user_id, created_at) VALUES (1, :member, '2026-01-01')")

    with engine.begin() as conn:
        conn.execute(sign, {"member": 1})
        conn.execute(sign, {"member": 2})
    with pytest.raises(sa.exc.IntegrityError), engine.begin() as conn:
        conn.execute(sign, {"member": 1})


def test_downgrade_drops_the_tables_and_upgrade_brings_them_back(alembic_db):
    cfg, engine = alembic_db
    command.upgrade(cfg, REVISION)
    assert _present(engine) == TABLES

    command.downgrade(cfg, PREVIOUS)
    assert _present(engine) == set()

    command.upgrade(cfg, REVISION)
    assert _present(engine) == TABLES

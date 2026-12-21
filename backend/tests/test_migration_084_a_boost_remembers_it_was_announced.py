"""Migration 084: the column that keeps a boost from being announced twice."""
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command

from tests._migration_helpers import alembic_db_at

REVISION = "084_a_boost_remembers_it_was_announced"
PREVIOUS = "083_old_trophies_are_already_announced"
TABLE = "xp_boost_events"
COLUMN = "announced_at"


@pytest.fixture
def alembic_db(workspace_tmp_path, monkeypatch):
    with alembic_db_at(PREVIOUS, Path(workspace_tmp_path), monkeypatch) as (cfg, engine):
        with engine.begin() as conn:
            conn.execute(sa.text(f"ALTER TABLE {TABLE} DROP COLUMN {COLUMN}"))
        yield cfg, engine


def _columns(engine) -> set[str]:
    engine.dispose()
    return {c["name"] for c in sa.inspect(engine).get_columns(TABLE)}


def test_upgrade_adds_the_column_and_leaves_the_boosts_alone(alembic_db):
    cfg, engine = alembic_db
    with engine.begin() as conn:
        conn.execute(
            sa.text(
                f"INSERT INTO {TABLE} (name, multiplier, starts_at, ends_at, enabled) "
                "VALUES ('Test Boost', 2.0, '2026-01-01', '2026-01-02', 1)"
            )
        )
    assert COLUMN not in _columns(engine)

    command.upgrade(cfg, REVISION)

    assert COLUMN in _columns(engine)
    with engine.begin() as conn:
        told = conn.execute(sa.text(f"SELECT {COLUMN} FROM {TABLE}")).scalar_one()
    # Empty on a boost that was already running: it gets its announcement at
    # the next pass, which is what a member expects of a boost in progress.
    assert told is None


def test_downgrade_takes_the_column_back_out(alembic_db):
    cfg, engine = alembic_db
    command.upgrade(cfg, REVISION)
    assert COLUMN in _columns(engine)

    command.downgrade(cfg, PREVIOUS)

    assert COLUMN not in _columns(engine)

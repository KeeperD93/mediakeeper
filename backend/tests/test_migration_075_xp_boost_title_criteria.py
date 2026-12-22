"""Migration 075: ``xp_boost_events.title_criteria``, empty on every existing bonus.

Bootstraps a fresh SQLite DB from the current metadata, drops the column the
metadata already holds, stamps it at 074, then runs the 075 upgrade, its
downgrade and the upgrade again.
"""
from __future__ import annotations

from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command

from tests._migration_helpers import alembic_db_at

REVISION = "075_xp_boost_title_criteria"
PREVIOUS = "074_help_xp_levels_rewrite"
COLUMN = "title_criteria"


@pytest.fixture
def alembic_db(workspace_tmp_path, monkeypatch):
    with alembic_db_at(PREVIOUS, Path(workspace_tmp_path), monkeypatch) as (cfg, engine):
        with engine.begin() as conn:
            conn.execute(sa.text(f"ALTER TABLE xp_boost_events DROP COLUMN {COLUMN}"))
        yield cfg, engine


def _columns(engine) -> set[str]:
    return {c["name"] for c in sa.inspect(engine).get_columns("xp_boost_events")}


def _seed_event(engine) -> None:
    with engine.begin() as conn:
        conn.execute(sa.text(
            "INSERT INTO xp_boost_events (id, name, multiplier, starts_at, ends_at, enabled) "
            "VALUES (1, 'Test Boost', 2.0, '2026-12-01 00:00:00', '2026-12-31 23:59:59', 1)"
        ))


def test_upgrade_leaves_existing_events_without_criteria(alembic_db):
    cfg, engine = alembic_db
    _seed_event(engine)

    command.upgrade(cfg, REVISION)

    assert COLUMN in _columns(engine)
    with engine.connect() as conn:
        criteria = conn.execute(sa.text(f"SELECT {COLUMN} FROM xp_boost_events")).scalar_one()
    assert criteria is None  # an event already running keeps covering every title


def test_downgrade_drops_the_column_and_upgrade_restores_it(alembic_db):
    cfg, engine = alembic_db
    _seed_event(engine)
    command.upgrade(cfg, REVISION)
    command.downgrade(cfg, PREVIOUS)
    assert COLUMN not in _columns(engine)

    command.upgrade(cfg, REVISION)
    assert COLUMN in _columns(engine)

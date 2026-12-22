"""Migration 086: the column that keeps an event from being announced twice."""
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command

from tests._migration_helpers import alembic_db_at

REVISION = "086_an_event_remembers_the_start_it_announced"
PREVIOUS = "085_a_request_remembers_announced_seasons"
TABLE = "mk_events"
COLUMN = "announced_for"


@pytest.fixture
def alembic_db(workspace_tmp_path, monkeypatch):
    with alembic_db_at(PREVIOUS, Path(workspace_tmp_path), monkeypatch) as (cfg, engine):
        with engine.begin() as conn:
            conn.execute(sa.text(f"ALTER TABLE {TABLE} DROP COLUMN {COLUMN}"))
        yield cfg, engine


def _columns(engine) -> set[str]:
    engine.dispose()
    return {c["name"] for c in sa.inspect(engine).get_columns(TABLE)}


def test_upgrade_adds_the_column_and_leaves_the_events_alone(alembic_db):
    cfg, engine = alembic_db
    with engine.begin() as conn:
        conn.execute(
            sa.text(
                f"INSERT INTO {TABLE} (title, kind, tmdb_ids, scheduled_at, status) "
                "VALUES ('Test Movie night', 'public', '[]', '2026-01-01', 'scheduled')"
            )
        )
    assert COLUMN not in _columns(engine)

    command.upgrade(cfg, REVISION)

    assert COLUMN in _columns(engine)
    with engine.begin() as conn:
        announced = conn.execute(sa.text(f"SELECT {COLUMN} FROM {TABLE}")).scalar_one()
    # Empty on an event already planned: nobody was told, so its room opening
    # is still to be announced.
    assert announced is None


def test_downgrade_takes_the_column_back_out(alembic_db):
    cfg, engine = alembic_db
    command.upgrade(cfg, REVISION)
    assert COLUMN in _columns(engine)

    command.downgrade(cfg, PREVIOUS)

    assert COLUMN not in _columns(engine)

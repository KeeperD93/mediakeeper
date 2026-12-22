"""Migration 088: every device starts with no timeout on record, set aside or not."""
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command

from tests._migration_helpers import alembic_db_at

REVISION = "088_a_slow_device_is_set_aside"
PREVIOUS = "087_news_and_releases_are_told_once"
TABLE = "push_subscriptions"
ADDED = {"timeouts", "aside_until"}


@pytest.fixture
def alembic_db(workspace_tmp_path, monkeypatch):
    with alembic_db_at(PREVIOUS, Path(workspace_tmp_path), monkeypatch) as (cfg, engine):
        with engine.begin() as conn:
            for column in ADDED:
                conn.execute(sa.text(f"ALTER TABLE {TABLE} DROP COLUMN {column}"))
            conn.execute(sa.text(
                "INSERT INTO users (username, hashed_password, is_active, must_change_password) "
                "VALUES ('alice', 'x', 1, 0)"
            ))
            conn.execute(sa.text(
                f"INSERT INTO {TABLE} (user_id, endpoint, p256dh, auth) VALUES (1, 'e', 'k', 'a')"
            ))
        yield cfg, engine


def _columns(engine) -> set[str]:
    engine.dispose()
    return {c["name"] for c in sa.inspect(engine).get_columns(TABLE)}


def test_a_device_held_before_starts_with_a_clean_record(alembic_db):
    cfg, engine = alembic_db

    command.upgrade(cfg, REVISION)

    with engine.begin() as conn:
        row = conn.execute(sa.text(f"SELECT timeouts, aside_until FROM {TABLE}")).one()
    assert tuple(row) == (0, None)


def test_downgrade_takes_both_columns_back_out(alembic_db):
    cfg, engine = alembic_db
    command.upgrade(cfg, REVISION)
    assert ADDED <= _columns(engine)

    command.downgrade(cfg, PREVIOUS)

    assert not ADDED & _columns(engine)

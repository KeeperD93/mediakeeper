"""Migration 070: ``user_profiles.onboarding_completed_at``, empty for every profile.

Bootstraps a fresh SQLite DB from the current metadata, drops the column the
metadata already holds, stamps it at 069, then runs the 070 upgrade, its
downgrade and the upgrade again.
"""
from __future__ import annotations

from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command

from tests._migration_helpers import alembic_db_at

REVISION = "070_profile_onboarding"
PREVIOUS = "069_profile_level_floor"


@pytest.fixture
def alembic_db(workspace_tmp_path, monkeypatch):
    with alembic_db_at(PREVIOUS, Path(workspace_tmp_path), monkeypatch) as (cfg, engine):
        with engine.begin() as conn:
            conn.execute(sa.text("ALTER TABLE user_profiles DROP COLUMN onboarding_completed_at"))
        yield cfg, engine


def _columns(engine) -> set[str]:
    return {c["name"] for c in sa.inspect(engine).get_columns("user_profiles")}


def test_upgrade_adds_an_empty_column_for_existing_profiles(alembic_db):
    cfg, engine = alembic_db
    with engine.begin() as conn:
        conn.execute(sa.text(
            "INSERT INTO users (id, username, hashed_password, is_active, must_change_password) "
            "VALUES (1, 'alice', 'x', 1, 0)"
        ))
        conn.execute(sa.text(
            "INSERT INTO user_profiles (user_id, display_name) VALUES (1, 'Alice')"
        ))

    command.upgrade(cfg, REVISION)

    assert "onboarding_completed_at" in _columns(engine)
    with engine.connect() as conn:
        done = conn.execute(sa.text("SELECT onboarding_completed_at FROM user_profiles")).scalar_one()
    assert done is None  # the wizard opens once for existing accounts too


def test_downgrade_drops_the_column_and_upgrade_restores_it(alembic_db):
    cfg, engine = alembic_db
    command.upgrade(cfg, REVISION)
    command.downgrade(cfg, PREVIOUS)
    assert "onboarding_completed_at" not in _columns(engine)

    command.upgrade(cfg, REVISION)
    assert "onboarding_completed_at" in _columns(engine)

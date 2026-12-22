"""Robustness tests for migration 053 (user_profiles.selected_title backfill).

The achievements feature shipped with ``selected_title`` on the
``UserProfile`` model but no Alembic migration to back it. Production
deployments using ``MK_DB_SCHEMA_MODE=validate`` ended up with the
table but without the column, breaking ``/api/auth/portal-login`` and
the ``expire_users`` scheduler with a hard ``UndefinedColumnError`` —
see migration 053 docstring for the full story.

This file asserts:
* The migration is idempotent on SQLite (upgrade → downgrade →
  re-upgrade leaves the schema stable).
* The post-condition raises if the column is still missing after the
  DDL, mirroring the 048 canary pattern.
"""
from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest
import sqlalchemy as sa
from alembic import command

from tests._migration_helpers import alembic_db_at

_PRE_053_REV = "052_mk_events_max_participants"
_TARGET_REV = "053_user_profile_selected_title"
_TABLE = "user_profiles"
_COLUMN = "selected_title"


@pytest.fixture
def alembic_db(workspace_tmp_path, monkeypatch):
    """Bootstrap a SQLite DB at post-053 metadata, stamped at 052."""
    with alembic_db_at(_PRE_053_REV, Path(workspace_tmp_path), monkeypatch) as db:
        yield db


def _columns(engine, table: str) -> set[str]:
    return {c["name"] for c in sa.inspect(engine).get_columns(table)}


def test_upgrade_adds_selected_title(alembic_db):
    cfg, engine = alembic_db

    with engine.begin() as conn:
        conn.exec_driver_sql(f'ALTER TABLE {_TABLE} DROP COLUMN {_COLUMN}')

    assert _COLUMN not in _columns(engine, _TABLE), (
        "Precondition: column must be absent before upgrade"
    )

    command.upgrade(cfg, _TARGET_REV)

    assert _COLUMN in _columns(engine, _TABLE), (
        f"Migration 053 did not add {_TABLE}.{_COLUMN}"
    )


def test_idempotent_upgrade_downgrade_upgrade(alembic_db):
    cfg, engine = alembic_db

    with engine.begin() as conn:
        conn.exec_driver_sql(f'ALTER TABLE {_TABLE} DROP COLUMN {_COLUMN}')

    command.upgrade(cfg, _TARGET_REV)
    assert _COLUMN in _columns(engine, _TABLE)

    command.downgrade(cfg, _PRE_053_REV)
    assert _COLUMN not in _columns(engine, _TABLE)

    command.upgrade(cfg, _TARGET_REV)
    assert _COLUMN in _columns(engine, _TABLE)


def test_post_condition_raises_on_silent_failure(alembic_db):
    """Mock the inspector to keep reporting the column missing after DDL.

    Proves the safety net against the historical batch_alter_table silent
    no-op observed in 045-048.
    """
    cfg, engine = alembic_db

    with engine.begin() as conn:
        conn.exec_driver_sql(f'ALTER TABLE {_TABLE} DROP COLUMN {_COLUMN}')

    class _FakeInspector:
        def get_columns(self, table):
            return [{"name": "id"}]

    with patch("sqlalchemy.inspect", return_value=_FakeInspector()):
        with pytest.raises(RuntimeError, match="Migration 053 silently failed"):
            command.upgrade(cfg, _TARGET_REV)

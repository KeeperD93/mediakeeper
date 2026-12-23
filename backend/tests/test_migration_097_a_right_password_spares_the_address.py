"""The failures already stored still count against their address, and the older version finds
its table back."""
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command

from models.security import SecurityAttempt
from tests._migration_helpers import alembic_db_at

REVISION = "097_a_right_password_spares_the_address"
PREVIOUS = "096_a_watched_title_is_remembered"
TABLE = "security_attempts"


@pytest.fixture
def alembic_db(workspace_tmp_path, monkeypatch):
    """An instance of the version before, where somebody had failed to sign in."""
    with alembic_db_at(PREVIOUS, Path(workspace_tmp_path), monkeypatch) as (cfg, engine):
        with engine.begin() as conn:
            conn.execute(sa.text(f"ALTER TABLE {TABLE} DROP COLUMN on_address"))
            _older_version_logs(conn)
        yield cfg, engine


def _older_version_logs(conn) -> None:
    conn.execute(sa.text(
        f"INSERT INTO {TABLE} (ip, username, scope, success, created_at) "
        "VALUES ('198.51.100.34', 'admin', 'admin', 0, CURRENT_TIMESTAMP)"
    ))


def _columns(engine) -> dict[str, dict]:
    engine.dispose()
    return {column["name"]: column for column in sa.inspect(engine).get_columns(TABLE)}


def test_the_failures_already_stored_still_count_against_their_address(alembic_db):
    cfg, engine = alembic_db

    command.upgrade(cfg, REVISION)

    columns = _columns(engine)
    assert set(columns) == set(SecurityAttempt.__table__.columns.keys())
    assert columns["on_address"]["nullable"] is False
    with engine.begin() as conn:
        assert conn.execute(sa.text(f"SELECT on_address FROM {TABLE}")).scalars().all() == [1]


def test_the_older_version_finds_its_table_back(alembic_db):
    cfg, engine = alembic_db
    before = set(_columns(engine))
    command.upgrade(cfg, REVISION)

    command.downgrade(cfg, PREVIOUS)

    assert set(_columns(engine)) == before
    with engine.begin() as conn:
        _older_version_logs(conn)
    command.upgrade(cfg, REVISION)
    with engine.begin() as conn:
        assert conn.execute(sa.text(f"SELECT on_address FROM {TABLE}")).scalars().all() == [1, 1]

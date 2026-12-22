"""Migration 087: what is already out counts as told, what is still to come does not,
and an instance that has accounts is told apart from a new one."""
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command

from tests._migration_helpers import alembic_db_at

REVISION = "087_news_and_releases_are_told_once"
PREVIOUS = "086_an_event_remembers_the_start_it_announced"


@pytest.fixture
def alembic_db(workspace_tmp_path, monkeypatch):
    with alembic_db_at(PREVIOUS, Path(workspace_tmp_path), monkeypatch) as (cfg, engine):
        with engine.begin() as conn:
            conn.execute(sa.text("ALTER TABLE news DROP COLUMN announced_at"))
            conn.execute(sa.text(
                "INSERT INTO news (title, content, start_at) VALUES "
                "('out at once', 'x', NULL), ('out since', 'x', '2026-01-01 00:00:00'), "
                "('to come', 'x', '2999-01-01 00:00:00')"
            ))
        yield cfg, engine


def _add_an_account(engine) -> None:
    with engine.begin() as conn:
        conn.execute(sa.text(
            "INSERT INTO users (username, hashed_password, is_active, must_change_password) "
            "VALUES ('alice', 'x', 1, 0)"
        ))


def _version(engine) -> str | None:
    with engine.begin() as conn:
        return conn.execute(
            sa.text("SELECT value FROM settings WHERE key = 'portal.announced_version'")
        ).scalar_one_or_none()


def test_upgrade_marks_only_the_news_already_out(alembic_db):
    cfg, engine = alembic_db

    command.upgrade(cfg, REVISION)

    with engine.begin() as conn:
        told = dict(conn.execute(
            sa.text("SELECT title, announced_at IS NOT NULL FROM news")
        ).all())
    assert told == {"out at once": 1, "out since": 1, "to come": 0}


def test_an_instance_with_accounts_is_given_the_release_before(alembic_db):
    cfg, engine = alembic_db
    _add_an_account(engine)

    command.upgrade(cfg, REVISION)

    assert _version(engine) == "1.0.0-rc.10"


def test_a_new_instance_is_given_none(alembic_db):
    cfg, engine = alembic_db

    command.upgrade(cfg, REVISION)

    assert _version(engine) is None


def test_an_instance_that_holds_a_version_keeps_it(alembic_db):
    """Going down and up again must neither break nor announce a version twice."""
    cfg, engine = alembic_db
    _add_an_account(engine)
    command.upgrade(cfg, REVISION)
    with engine.begin() as conn:
        conn.execute(sa.text(
            "UPDATE settings SET value = '1.2.3' WHERE key = 'portal.announced_version'"
        ))

    command.downgrade(cfg, PREVIOUS)
    engine.dispose()
    assert "announced_at" not in {c["name"] for c in sa.inspect(engine).get_columns("news")}
    command.upgrade(cfg, REVISION)

    assert _version(engine) == "1.2.3"

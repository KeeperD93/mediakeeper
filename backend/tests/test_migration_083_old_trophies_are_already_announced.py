"""Migration 083: trophies won before the bell knew about them count as announced.

Bootstraps a fresh SQLite DB at the previous revision, seeds unlocked and
locked rows as they were (``notified`` false throughout), then runs the upgrade.
"""
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command

from tests._migration_helpers import alembic_db_at

REVISION = "083_old_trophies_are_already_announced"
PREVIOUS = "082_a_member_picks_what_tells_them"


@pytest.fixture
def alembic_db(workspace_tmp_path, monkeypatch):
    with alembic_db_at(PREVIOUS, Path(workspace_tmp_path), monkeypatch) as (cfg, engine):
        with engine.begin() as conn:
            conn.execute(
                sa.text(
                    "INSERT INTO users "
                    "(username, hashed_password, is_active, must_change_password) "
                    "VALUES ('alice', 'x', 1, 0)"
                )
            )
            conn.execute(
                sa.text(
                    "INSERT INTO achievements (id, category, name_key, description_key, "
                    "icon, threshold, condition_type) VALUES "
                    "('won', 'watch', 'k1', 'd1', 'i', 1, 'probe'), "
                    "('open', 'watch', 'k2', 'd2', 'i', 1, 'probe')"
                )
            )
            conn.execute(
                sa.text(
                    "INSERT INTO user_achievements "
                    "(user_id, achievement_id, progress, unlocked, notified) VALUES "
                    "(1, 'won', 1, 1, 0), (1, 'open', 0, 0, 0)"
                )
            )
        yield cfg, engine


def _flags(engine) -> dict[str, int]:
    with engine.begin() as conn:
        rows = conn.execute(
            sa.text("SELECT achievement_id, notified FROM user_achievements")
        ).all()
    return {achievement_id: notified for achievement_id, notified in rows}


def test_upgrade_marks_only_the_trophies_already_won(alembic_db):
    cfg, engine = alembic_db
    assert _flags(engine) == {"won": 0, "open": 0}

    command.upgrade(cfg, REVISION)

    # The one still to win keeps its flag: winning it is what tells the bell.
    assert _flags(engine) == {"won": 1, "open": 0}


def test_downgrade_puts_the_flag_back_where_it_said_nothing(alembic_db):
    cfg, engine = alembic_db
    command.upgrade(cfg, REVISION)

    command.downgrade(cfg, PREVIOUS)

    assert _flags(engine) == {"won": 0, "open": 0}

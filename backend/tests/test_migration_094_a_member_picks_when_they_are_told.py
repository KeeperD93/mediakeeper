"""Migration 094: the hours a member keeps, all off at the start, and the windows in
which their messages wait to leave as one."""
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command

from models.portal.notification_settings import UserNotificationSettings
from models.portal.push_window import PushWindow
from tests._migration_helpers import alembic_db_at

REVISION = "094_a_member_picks_when_they_are_told"
PREVIOUS = "092_names_in_other_alphabets_stay_apart"
SETTINGS = "user_notification_settings"
WINDOWS = "push_windows"
ADDED = {
    "quiet_enabled", "quiet_from", "quiet_until",
    "summary_enabled", "summary_at", "summary_from", "summary_settled_at",
}


@pytest.fixture
def alembic_db(workspace_tmp_path, monkeypatch):
    """The database of an instance where Alice had already turned a line off."""
    with alembic_db_at(PREVIOUS, Path(workspace_tmp_path), monkeypatch) as (cfg, engine):
        with engine.begin() as conn:
            conn.execute(sa.text(f"DROP TABLE {WINDOWS}"))
            for column in ADDED:
                conn.execute(sa.text(f"ALTER TABLE {SETTINGS} DROP COLUMN {column}"))
            conn.execute(sa.text(
                "INSERT INTO users (username, hashed_password, is_active, must_change_password) "
                "VALUES ('alice', 'x', 1, 0)"
            ))
            conn.execute(sa.text(
                f"INSERT INTO {SETTINGS} (user_id, situations) VALUES (1, '{{\"level_up\": false}}')"
            ))
        yield cfg, engine


def _columns(engine, table: str) -> dict[str, dict]:
    engine.dispose()
    return {column["name"]: column for column in sa.inspect(engine).get_columns(table)}


def test_a_member_who_had_choices_keeps_them_and_starts_with_everything_off(alembic_db):
    cfg, engine = alembic_db

    command.upgrade(cfg, REVISION)

    with engine.begin() as conn:
        row = conn.execute(sa.text(
            "SELECT situations, quiet_enabled, quiet_from, quiet_until, summary_enabled, "
            f"summary_at, summary_from, summary_settled_at FROM {SETTINGS}"
        )).one()
    assert tuple(row) == ('{"level_up": false}', 0, "23:00:00", "07:00:00", 0, "09:00:00", None, None)


def test_the_tables_are_the_ones_the_code_reads(alembic_db):
    cfg, engine = alembic_db
    command.upgrade(cfg, REVISION)

    for table, model in ((SETTINGS, UserNotificationSettings), (WINDOWS, PushWindow)):
        columns = _columns(engine, table)
        expected = model.__table__.columns
        assert set(columns) == set(expected.keys())
        for name in (ADDED if table == SETTINGS else set(columns)) - {"id"}:
            assert columns[name]["nullable"] is expected[name].nullable, name


def test_a_member_holds_one_window_for_each_situation(alembic_db):
    cfg, engine = alembic_db
    command.upgrade(cfg, REVISION)
    engine.dispose()

    insert = sa.text(
        f"INSERT INTO {WINDOWS} (user_id, kind, closes_at) VALUES (1, :kind, '2026-01-01 12:00:00')"
    )
    with engine.begin() as conn:
        conn.execute(insert, [{"kind": "chat_mention"}, {"kind": "level_up"}])
    with pytest.raises(sa.exc.IntegrityError), engine.begin() as conn:
        conn.execute(insert, {"kind": "level_up"})


def test_downgrade_takes_it_all_back_out_and_leaves_the_choices(alembic_db):
    cfg, engine = alembic_db
    command.upgrade(cfg, REVISION)

    command.downgrade(cfg, PREVIOUS)

    assert not ADDED & set(_columns(engine, SETTINGS))
    assert WINDOWS not in sa.inspect(engine).get_table_names()
    with engine.begin() as conn:
        assert conn.execute(sa.text(f"SELECT situations FROM {SETTINGS}")).scalar() == '{"level_up": false}'

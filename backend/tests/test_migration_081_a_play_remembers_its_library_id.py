"""Migration 081: ``library_id`` on the plays and on the titles counted as watched.

The database is built from the current models, which already hold the column:
the round trip downgrade → upgrade is what proves the migration adds it back,
on both tables.
"""
import pytest
import sqlalchemy as sa
from alembic import command

from tests._migration_helpers import alembic_db_at

REVISION = "081_a_play_remembers_its_library_id"
PREVIOUS = "080_a_play_remembers_its_file"
TABLES = ("playback_sessions", "playback_completions")
COLUMN = "library_id"

_PLAY = (
    "INSERT INTO playback_sessions "
    "(id, session_key, user_id, user_name, item_id, item_name, item_type, library_name) "
    "VALUES (1, 'S-1:1', 'EMBY-1', 'Alice', 'MOVIE-1', 'Test Movie', 'Movie', 'Films')"
)
_DONE = (
    "INSERT INTO playback_completions "
    "(session_id, user_id, user_name, item_id, item_type, item_name, library_name, "
    "runtime_seconds, watched_seconds, completed_at) "
    "VALUES (1, 'EMBY-1', 'Alice', 'MOVIE-1', 'Movie', 'Test Movie', 'Films', "
    "7200, 7200, '2026-12-21 12:00:00')"
)


@pytest.fixture
def alembic_db(workspace_tmp_path, monkeypatch):
    with alembic_db_at(PREVIOUS, workspace_tmp_path, monkeypatch) as db:
        yield db


def _columns(engine, table: str) -> set[str]:
    return {c["name"] for c in sa.inspect(engine).get_columns(table)}


def test_the_column_goes_and_comes_back_on_both_tables(alembic_db):
    cfg, engine = alembic_db
    command.upgrade(cfg, REVISION)  # built from the models: nothing to add
    assert all(COLUMN in _columns(engine, table) for table in TABLES)

    command.downgrade(cfg, PREVIOUS)
    assert not any(COLUMN in _columns(engine, table) for table in TABLES)

    command.upgrade(cfg, REVISION)
    assert all(COLUMN in _columns(engine, table) for table in TABLES)


def test_the_rows_already_recorded_keep_their_name_and_hold_no_id(alembic_db):
    """No backfill: the migration must not read the library cache, whose names
    are exactly what a rename moves. The repair task stamps these rows later."""
    cfg, engine = alembic_db
    with engine.begin() as conn:
        conn.execute(sa.text(_PLAY))
        conn.execute(sa.text(_DONE))

    command.downgrade(cfg, PREVIOUS)
    command.upgrade(cfg, REVISION)

    with engine.connect() as conn:
        play = conn.execute(
            sa.text(f"SELECT library_name, {COLUMN} FROM playback_sessions")
        ).one()
        done = conn.execute(
            sa.text(f"SELECT library_name, {COLUMN} FROM playback_completions")
        ).one()
    assert (play.library_name, play.library_id) == ("Films", None)
    assert (done.library_name, done.library_id) == ("Films", None)


def test_an_id_can_be_written_once_the_column_is_there(alembic_db):
    cfg, engine = alembic_db
    command.downgrade(cfg, PREVIOUS)
    command.upgrade(cfg, REVISION)

    with engine.begin() as conn:
        conn.execute(sa.text(_PLAY))
        conn.execute(sa.text(f"UPDATE playback_sessions SET {COLUMN} = 'lib-12345'"))
        stored = conn.execute(sa.text(f"SELECT {COLUMN} FROM playback_sessions")).scalar_one()
    assert stored == "lib-12345"

"""Migration 080: ``playback_sessions.file_name``, the file each play played.

The database is built from the current models, which already hold the column:
the round trip downgrade → upgrade is what proves the migration adds it back.
"""
import pytest
import sqlalchemy as sa
from alembic import command

from tests._migration_helpers import alembic_db_at

REVISION = "080_a_play_remembers_its_file"
PREVIOUS = "079_help_notifications_rewrite"
TABLE = "playback_sessions"
COLUMN = "file_name"

_PLAY = (
    f"INSERT INTO {TABLE} (session_key, user_id, user_name, item_id, item_name, item_type) "
    "VALUES ('S-1:1', 'EMBY-1', 'Alice', 'MOVIE-1', 'Test Movie', 'Movie')"
)


@pytest.fixture
def alembic_db(workspace_tmp_path, monkeypatch):
    with alembic_db_at(PREVIOUS, workspace_tmp_path, monkeypatch) as db:
        yield db


def _columns(engine) -> set[str]:
    return {c["name"] for c in sa.inspect(engine).get_columns(TABLE)}


def test_the_column_goes_and_comes_back(alembic_db):
    cfg, engine = alembic_db
    command.upgrade(cfg, REVISION)  # built from the models: nothing to add
    assert COLUMN in _columns(engine)

    command.downgrade(cfg, PREVIOUS)
    assert COLUMN not in _columns(engine)

    command.upgrade(cfg, REVISION)
    assert COLUMN in _columns(engine)


def test_the_plays_already_recorded_keep_their_own_and_stay_empty(alembic_db):
    cfg, engine = alembic_db
    with engine.begin() as conn:
        conn.execute(sa.text(_PLAY))

    command.downgrade(cfg, PREVIOUS)
    command.upgrade(cfg, REVISION)

    with engine.connect() as conn:
        row = conn.execute(sa.text(f"SELECT item_name, {COLUMN} FROM {TABLE}")).one()
    assert row.item_name == "Test Movie"
    assert row.file_name is None


def test_a_file_name_can_be_written_once_the_column_is_there(alembic_db):
    cfg, engine = alembic_db
    command.downgrade(cfg, PREVIOUS)
    command.upgrade(cfg, REVISION)

    with engine.begin() as conn:
        conn.execute(sa.text(_PLAY))
        conn.execute(sa.text(f"UPDATE {TABLE} SET {COLUMN} = 'Test.Movie.mkv'"))
        assert conn.execute(sa.text(f"SELECT {COLUMN} FROM {TABLE}")).scalar_one() == "Test.Movie.mkv"

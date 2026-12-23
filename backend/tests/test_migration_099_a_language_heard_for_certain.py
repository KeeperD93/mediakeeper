"""Migration 099: ``playback_sessions.language_certain``, empty on every play already recorded.

The database is built from the current models, which already hold the column:
the round trip downgrade → upgrade is what proves the migration adds it back.
"""
import sqlalchemy as sa
from alembic import command

from tests._migration_helpers import alembic_db_at, postgres_db_at
from tests._postgres_database import needs_postgres

REVISION = "099_a_language_heard_for_certain"
PREVIOUS = "098_a_name_reset_before_the_update_stays_refused"
_PLAY = sa.text(
    "INSERT INTO playback_sessions (session_key, user_id, user_name, item_id, item_name, item_type, audio_language) "
    "VALUES ('S-1:1', 'EMBY-1', 'Alice', 'MOVIE-1', 'Test Movie', 'Movie', 'fre')"
)


def _columns(conn) -> set[str]:
    return {column["name"] for column in sa.inspect(conn).get_columns("playback_sessions")}


def _plays(conn) -> list[tuple]:
    return [tuple(row) for row in conn.execute(sa.text("SELECT audio_language, language_certain FROM playback_sessions"))]


def _goes_and_comes_back(cfg, run) -> None:
    command.upgrade(cfg, REVISION)  # built from the models: nothing to add
    run(lambda conn: conn.execute(_PLAY))
    command.downgrade(cfg, PREVIOUS)
    assert "language_certain" not in run(_columns)
    command.upgrade(cfg, REVISION)
    assert run(_plays) == [("fre", None)]
    run(lambda conn: conn.execute(sa.text("UPDATE playback_sessions SET language_certain = TRUE")))
    assert run(_plays) == [("fre", True)]


def test_the_plays_already_recorded_are_not_asked_about_yet(workspace_tmp_path, monkeypatch):
    with alembic_db_at(PREVIOUS, workspace_tmp_path, monkeypatch) as (cfg, engine):
        def run(step):
            with engine.begin() as conn:
                return step(conn)

        _goes_and_comes_back(cfg, run)


@needs_postgres
def test_the_same_on_postgresql():
    _goes_and_comes_back(*postgres_db_at(PREVIOUS))

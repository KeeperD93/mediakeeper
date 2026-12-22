"""Migration 092: what is now remembered of a watched title.

The database is built from the current models, which already hold everything:
the round trip downgrade → upgrade is what proves the migration adds it back.
"""
import pytest
import sqlalchemy as sa
from alembic import command

from tests._migration_helpers import alembic_db_at

REVISION = "092_a_watched_title_is_remembered"
PREVIOUS = "090_a_title_can_be_marked_adult_by_hand"
ADDED = {
    "playback_sessions": {"series_id", "runtime_ticks"},
    "playback_completions": {"series_id"},
    "emby_tmdb_index": {"collection_id", "enriched_at"},
}


@pytest.fixture
def alembic_db(workspace_tmp_path, monkeypatch):
    with alembic_db_at(PREVIOUS, workspace_tmp_path, monkeypatch) as db:
        yield db


def _columns(engine, table: str) -> set[str]:
    return {column["name"] for column in sa.inspect(engine).get_columns(table)}


def test_the_columns_go_and_come_back(alembic_db):
    cfg, engine = alembic_db
    command.upgrade(cfg, REVISION)  # built from the models: nothing to add
    assert all(columns <= _columns(engine, table) for table, columns in ADDED.items())

    command.downgrade(cfg, PREVIOUS)
    assert not any(columns & _columns(engine, table) for table, columns in ADDED.items())

    command.upgrade(cfg, REVISION)
    assert all(columns <= _columns(engine, table) for table, columns in ADDED.items())


def test_the_plays_already_recorded_are_untouched(alembic_db):
    cfg, engine = alembic_db
    with engine.begin() as conn:
        conn.execute(sa.text(
            "INSERT INTO playback_sessions "
            "(session_key, user_id, user_name, item_id, item_name, item_type, series_name, duration_ticks) "
            "VALUES ('js_1', 'EMBY-1', 'Alice', 'EP-1', 'An episode', 'Episode', 'Test Series', 0)"
        ))

    command.downgrade(cfg, PREVIOUS)
    command.upgrade(cfg, REVISION)

    with engine.connect() as conn:
        play = conn.execute(sa.text(
            "SELECT series_name, duration_ticks, series_id, runtime_ticks FROM playback_sessions"
        )).one()
    assert tuple(play) == ("Test Series", 0, None, None)


def test_only_the_films_and_the_unknown_are_left_to_ask_about(alembic_db):
    cfg, engine = alembic_db
    command.downgrade(cfg, PREVIOUS)
    with engine.begin() as conn:
        conn.execute(sa.text(
            "INSERT INTO emby_tmdb_index (emby_item_id, tmdb_id, media_type, original_language) VALUES "
            "('film', 1, 'movie', 'fr'), ('series', 2, 'tv', 'en'), ('new-series', 3, 'tv', NULL)"
        ))

    command.upgrade(cfg, REVISION)

    with engine.connect() as conn:
        left = conn.execute(sa.text("SELECT emby_item_id FROM emby_tmdb_index WHERE enriched_at IS NULL")).scalars()
        assert set(left) == {"film", "new-series"}

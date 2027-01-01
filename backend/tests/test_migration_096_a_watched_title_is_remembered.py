"""Migration 096: what is now remembered of a watched title.

The database is built from the current models, which already hold everything:
the round trip downgrade → upgrade is what proves the migration adds it back.
"""
import pytest
import sqlalchemy as sa
from alembic import command

from tests._migration_helpers import alembic_db_at

REVISION = "096_a_watched_title_is_remembered"
PREVIOUS = "095_help_when_you_are_told"
ADDED = {
    "playback_sessions": {"series_id", "runtime_ticks"},
    "playback_completions": {"series_id"},
    "emby_tmdb_index": {"collection_id", "enriched_at"},
}
# Columns of ``removed_titles`` a later migration brought.
BROUGHT_LATER = {"genre_ids", "christmas", "runtime_minutes"}


@pytest.fixture
def alembic_db(workspace_tmp_path, monkeypatch):
    with alembic_db_at(PREVIOUS, workspace_tmp_path, monkeypatch) as db:
        yield db


def _go_back(cfg) -> None:
    """To the database as it was before: stamped there, it has nothing to undo by itself."""
    command.upgrade(cfg, REVISION)
    command.downgrade(cfg, PREVIOUS)


def _removed_titles(engine) -> tuple[dict, list]:
    inspector = sa.inspect(engine)
    columns = {
        column["name"]: (str(column["type"]), column["nullable"]) for column in inspector.get_columns("removed_titles")
        if column["name"] not in BROUGHT_LATER
    }
    return columns, [(index["name"], index["unique"]) for index in inspector.get_indexes("removed_titles")]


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


def test_the_table_comes_back_as_the_model_describes_it(alembic_db):
    cfg, engine = alembic_db
    described = _removed_titles(engine)
    _go_back(cfg)
    assert not sa.inspect(engine).has_table("removed_titles")

    command.upgrade(cfg, REVISION)

    assert _removed_titles(engine) == described


def test_the_plays_already_recorded_are_untouched(alembic_db):
    cfg, engine = alembic_db
    _go_back(cfg)
    with engine.begin() as conn:
        conn.execute(sa.text(
            "INSERT INTO playback_sessions "
            "(session_key, user_id, user_name, item_id, item_name, item_type, series_name, duration_ticks) "
            "VALUES ('js_1', 'EMBY-1', 'Alice', 'EP-1', 'An episode', 'Episode', 'Test Series', 0)"
        ))

    command.upgrade(cfg, REVISION)

    with engine.connect() as conn:
        play = conn.execute(sa.text(
            "SELECT series_name, duration_ticks, series_id, runtime_ticks FROM playback_sessions"
        )).one()
    assert tuple(play) == ("Test Series", 0, None, None)


def test_every_title_is_left_to_ask_about(alembic_db):
    """The language already there can be that of the title the id had before."""
    cfg, engine = alembic_db
    _go_back(cfg)
    with engine.begin() as conn:
        conn.execute(sa.text(
            "INSERT INTO emby_tmdb_index (emby_item_id, tmdb_id, media_type, original_language) VALUES "
            "('film', 1, 'movie', 'fr'), ('series', 2, 'tv', 'en'), ('new-series', 3, 'tv', NULL)"
        ))

    command.upgrade(cfg, REVISION)

    with engine.connect() as conn:
        left = conn.execute(sa.text("SELECT emby_item_id FROM emby_tmdb_index WHERE enriched_at IS NULL")).scalars()
        assert set(left) == {"film", "series", "new-series"}

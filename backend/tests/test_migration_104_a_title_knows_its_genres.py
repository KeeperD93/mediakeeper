"""Migration 104: a title knows its genres by their number, and whether it is a Christmas film.

The database is built from the current models, which already hold the columns: the round trip
downgrade → upgrade is what proves the migration adds them back. On SQLite, then on PostgreSQL.
"""
from datetime import UTC, datetime
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command

from models.portal.emby_tmdb_index import EmbyTmdbIndex
from models.portal.removed_title import RemovedTitle
from tests._migration_helpers import alembic_db_at, postgres_db_at
from tests._postgres_database import needs_postgres

REVISION = "104_a_title_knows_its_genres"
PREVIOUS = "103_a_trophy_waits_for_its_window"
MODELS = (EmbyTmdbIndex, RemovedTitle)
ADDED = {"genre_ids", "christmas"}
THEN = datetime(2026, 3, 1, tzinfo=UTC)


@pytest.fixture(params=["sqlite", pytest.param("postgresql", marks=needs_postgres)])
def alembic_db(request, workspace_tmp_path, monkeypatch):
    """The Alembic config, and what runs a function on a connection."""
    if request.param == "postgresql":
        yield postgres_db_at(PREVIOUS)
        return
    with alembic_db_at(PREVIOUS, Path(workspace_tmp_path), monkeypatch) as (cfg, engine):
        def run(step):
            with engine.begin() as conn:
                return step(conn)
        yield cfg, run


def _columns(conn) -> list[dict]:
    return [
        {column["name"]: (str(column["type"]), column["nullable"]) for column in sa.inspect(conn).get_columns(model.__tablename__)}
        for model in MODELS
    ]


def test_the_columns_go_and_come_back_as_the_models_describe_them(alembic_db):
    cfg, run = alembic_db
    described = run(_columns)
    assert all(columns.keys() >= ADDED for columns in described)
    command.upgrade(cfg, REVISION)  # built from the models: nothing to add
    assert run(_columns) == described

    command.downgrade(cfg, PREVIOUS)
    assert not any(columns.keys() & ADDED for columns in run(_columns))

    command.upgrade(cfg, REVISION)
    assert run(_columns) == described


def test_what_is_known_of_a_title_stays_and_its_genres_are_still_to_ask(alembic_db):
    cfg, run = alembic_db
    command.upgrade(cfg, REVISION)
    command.downgrade(cfg, PREVIOUS)
    kept = {"emby_item_id": "film-1", "tmdb_id": 12345, "media_type": "movie", "original_language": "ja", "collection_id": 7}
    for model in MODELS:
        removed_at = {"removed_at": THEN} if model is RemovedTitle else {}
        run(lambda conn, values=kept | removed_at, model=model: conn.execute(sa.insert(model).values(enriched_at=THEN, **values)))

    command.upgrade(cfg, REVISION)

    for model in MODELS:
        row = run(lambda conn, model=model: conn.execute(sa.select(
            model.original_language, model.collection_id, model.enriched_at.is_not(None), model.genre_ids.is_(None), model.christmas,
        )).one())
        assert tuple(row) == ("ja", 7, True, True, None)
        run(lambda conn, model=model: conn.execute(sa.update(model).values(genre_ids=[27, 53], christmas=True)))
        assert tuple(run(lambda conn, model=model: conn.execute(sa.select(model.genre_ids, model.christmas)).one())) == ([27, 53], True)

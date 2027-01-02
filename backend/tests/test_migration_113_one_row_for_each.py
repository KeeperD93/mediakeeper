"""Migration 113: rows there twice come down to one, and no index stands for another.

The database is built from the current models, which already hold everything: the round trip
downgrade → upgrade is what proves the migration adds it back. On SQLite, then on PostgreSQL.
"""
from datetime import UTC, datetime
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command

import models.portal  # noqa: F401 - fills the metadata
from models.base import Base
from models.portal.chat import ChatMessage, ChatReport, ChatRoom
from models.portal.featured import FeaturedHero
from models.seen_alert import SeenAlert
from models.user import User
from tests._migration_helpers import alembic_db_at, postgres_db_at
from tests._postgres_database import needs_postgres

REVISION = "113_one_row_for_each"
PREVIOUS = "112_members_react_to_the_news"
NEW = {"uq_seen_alerts_user_alert", "uq_chat_reports_waiting", "uq_featured_heroes_title", "ix_playback_sessions_live"}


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


def _indexes(conn) -> dict[str, tuple]:
    inspector = sa.inspect(conn)
    return {
        one["name"]: (table, tuple(one["column_names"]), bool(one["unique"]), str(next(iter(one.get("dialect_options", {}).values()), "")))
        for table in inspector.get_table_names() for one in inspector.get_indexes(table)
    }


def test_the_indexes_go_and_come_back_as_the_models_describe_them(alembic_db):
    cfg, run = alembic_db
    described = run(_indexes)
    command.upgrade(cfg, REVISION)  # built from the models: nothing to add
    assert run(_indexes) == described

    command.downgrade(cfg, PREVIOUS)
    before = run(_indexes)
    assert described.keys() - before.keys() == NEW
    assert len(before.keys() - described.keys()) == 65

    command.upgrade(cfg, REVISION)
    assert run(_indexes) == described


def _fill(conn) -> None:
    now = {"created_at": datetime(2026, 12, 1, tzinfo=UTC)}
    conn.execute(sa.insert(User), [{"id": n, "username": f"member{n}", "hashed_password": "x"} for n in (1, 2)])
    conn.execute(sa.insert(ChatRoom), [
        {"id": 1, "type": "lounge", "name": "lounge"}, {"id": 2, "type": "request", "name": "lounge"}, {"id": 3, "type": "lounge", "name": "lounge"},
    ])
    conn.execute(sa.insert(ChatMessage), [
        {"id": n, "room_id": room, "user_id": 2, "content": "Hello"} for n, room in ((1, 1), (2, 1), (3, 3), (4, 2))
    ])
    conn.execute(sa.insert(SeenAlert), [
        {"id": row, "user_id": user, "alert_id": alert, "seen_at": now["created_at"]}
        for row, user, alert in ((1, 1, "a"), (2, 1, "a"), (3, 1, "b"), (4, 2, "a"), (5, 1, "a"))
    ])
    conn.execute(sa.insert(ChatReport), [
        {"id": row, "message_id": message, "reporter_id": reporter, "reason": reason, "handled": handled, **now}
        for row, message, reporter, reason, handled in (
            (1, 1, 1, None, False), (2, 1, 1, "Rude", False), (3, 1, 1, "Rude", True), (4, 1, 1, "Rude again", False),
            (5, 2, 1, "Spam", False), (6, 1, 2, "", False), (7, 1, None, None, False), (8, 1, None, None, False),
        )
    ])
    conn.execute(sa.insert(FeaturedHero), [
        {"id": row, "tmdb_id": tmdb_id, "media_type": kind, "title": "Test Movie", "sort_order": order, "active": active, **now}
        for row, tmdb_id, kind, order, active in (
            (1, 11, "movie", 3, True), (2, 11, "movie", 1, True), (3, 11, "movie", 0, False), (4, 11, "tv", 9, True),
            (5, 12, "movie", 2, False), (6, 12, "movie", 2, False), (7, 11, "movie", 1, True),
        )
    ])


def test_rows_there_twice_come_down_to_one_and_no_report_is_lost(alembic_db):
    cfg, run = alembic_db
    command.upgrade(cfg, REVISION)
    command.downgrade(cfg, PREVIOUS)
    run(_fill)
    command.upgrade(cfg, REVISION)

    def ids(query):
        return sorted(run(lambda conn: conn.execute(query).scalars().all()))

    assert ids(sa.select(SeenAlert.id)) == [1, 3, 4]
    assert ids(sa.select(ChatReport.id)) == [1, 2, 3, 4, 5, 6, 7, 8]
    # The one that says why, and those of an account gone, that nobody can tell apart.
    assert ids(sa.select(ChatReport.id).where(ChatReport.handled.is_(False))) == [2, 5, 6, 7, 8]
    # The one the banner shows first, then any.
    assert ids(sa.select(FeaturedHero.id)) == [4, 6, 7]
    # One lounge, that holds the messages of both, and the other rooms as they were.
    assert ids(sa.select(ChatRoom.id)) == [1, 2]
    assert ids(sa.select(ChatMessage.id).where(ChatMessage.room_id == 1)) == [1, 2, 3]
    assert ids(sa.select(ChatMessage.id).where(ChatMessage.room_id == 2)) == [4]


def test_no_index_begins_another():
    """It would be kept up to date with each row for nothing."""
    replaced = []
    for table in Base.metadata.tables.values():
        whole = {one.name: [column.name for column in one.columns] for one in table.indexes
                 if not any(one.dialect_options[name]["where"] is not None for name in ("postgresql", "sqlite"))}
        others = [[column.name for column in one.columns] for one in table.constraints
                  if isinstance(one, sa.PrimaryKeyConstraint | sa.UniqueConstraint)]
        for name, columns in whole.items():
            wider = others + [found for other, found in whole.items() if other != name]
            if any(found[:len(columns)] == columns for found in wider):
                replaced.append(name)
    assert replaced == []

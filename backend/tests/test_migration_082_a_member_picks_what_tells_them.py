"""Migration 082: the table that holds a member's notification choices.

Bootstraps a fresh SQLite DB from the current metadata — which already holds the
table — drops it to get back to the state before the migration, then runs the
upgrade, its downgrade and the upgrade again.
"""
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command

from tests._migration_helpers import alembic_db_at

REVISION = "082_a_member_picks_what_tells_them"
PREVIOUS = "081_a_play_remembers_its_library_id"
TABLE = "user_notification_settings"


@pytest.fixture
def alembic_db(workspace_tmp_path, monkeypatch):
    with alembic_db_at(PREVIOUS, Path(workspace_tmp_path), monkeypatch) as (cfg, engine):
        with engine.begin() as conn:
            conn.execute(sa.text(f"DROP TABLE {TABLE}"))
        yield cfg, engine


def _tables(engine) -> set[str]:
    return set(sa.inspect(engine).get_table_names())


def test_upgrade_creates_the_table_with_its_columns(alembic_db):
    cfg, engine = alembic_db
    assert TABLE not in _tables(engine)

    command.upgrade(cfg, REVISION)

    assert TABLE in _tables(engine)
    columns = {c["name"] for c in sa.inspect(engine).get_columns(TABLE)}
    assert columns == {"id", "user_id", "situations", "created_at", "updated_at"}


def test_one_account_holds_one_row(alembic_db):
    cfg, engine = alembic_db
    command.upgrade(cfg, REVISION)

    # A connection taken back from the pool answers ``PRAGMA index_list`` from
    # the schema it knew before the migration ran on another one: ask for a
    # fresh connection, or the index reads as absent though it exists.
    engine.dispose()
    indexes = sa.inspect(engine).get_indexes(TABLE)
    on_account = [i for i in indexes if tuple(i["column_names"]) == ("user_id",)]
    assert on_account and all(i["unique"] for i in on_account)

    insert = sa.text(f"INSERT INTO {TABLE} (user_id, situations) VALUES (:uid, :choices)")
    with engine.begin() as conn:
        conn.execute(insert, {"uid": 1, "choices": '{"request_available": false}'})
    with pytest.raises(sa.exc.IntegrityError):
        with engine.begin() as conn:
            conn.execute(insert, {"uid": 1, "choices": "{}"})


def test_downgrade_drops_the_table_and_upgrade_brings_it_back(alembic_db):
    cfg, engine = alembic_db
    command.upgrade(cfg, REVISION)
    assert TABLE in _tables(engine)

    command.downgrade(cfg, PREVIOUS)
    assert TABLE not in _tables(engine)

    command.upgrade(cfg, REVISION)
    assert TABLE in _tables(engine)

"""Migration 078: the table that holds one push box per account and per device.

Bootstraps a fresh SQLite DB from the current metadata — which already holds the
table — drops it to get back to the state before the migration, then runs the
upgrade, its downgrade and the upgrade again.
"""
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command

from tests._migration_helpers import alembic_db_at

REVISION = "078_a_device_holds_its_push_box"
PREVIOUS = "077_staff_hold_their_name"
TABLE = "push_subscriptions"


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
    assert columns == {
        "id",
        "user_id",
        "endpoint",
        "p256dh",
        "auth",
        "device_label",
        "created_at",
        "last_seen_at",
        "last_error_at",
    }


def test_upgrade_indexes_the_account_and_pins_one_row_per_address(alembic_db):
    cfg, engine = alembic_db
    command.upgrade(cfg, REVISION)

    # A connection taken back from the pool answers ``PRAGMA index_list`` from
    # the schema it knew before the migration ran on another one: ask for a
    # fresh connection, or the index reads as absent though it exists.
    engine.dispose()
    inspector = sa.inspect(engine)
    indexed = {tuple(i["column_names"]) for i in inspector.get_indexes(TABLE)}
    unique = {tuple(u["column_names"]) for u in inspector.get_unique_constraints(TABLE)}

    assert ("user_id",) in indexed
    assert ("endpoint",) in unique


def test_the_same_address_cannot_be_held_twice(alembic_db):
    cfg, engine = alembic_db
    command.upgrade(cfg, REVISION)

    insert = sa.text(
        f"INSERT INTO {TABLE} (user_id, endpoint, p256dh, auth) "
        "VALUES (:uid, :endpoint, :p256dh, :auth)"
    )
    row = {"endpoint": "https://push.example.net/push/abc", "p256dh": "k", "auth": "a"}
    with engine.begin() as conn:
        conn.execute(insert, {**row, "uid": 1})
    with pytest.raises(sa.exc.IntegrityError):
        with engine.begin() as conn:
            conn.execute(insert, {**row, "uid": 2})


def test_downgrade_drops_the_table_and_upgrade_brings_it_back(alembic_db):
    cfg, engine = alembic_db
    command.upgrade(cfg, REVISION)
    assert TABLE in _tables(engine)

    command.downgrade(cfg, PREVIOUS)
    assert TABLE not in _tables(engine)

    command.upgrade(cfg, REVISION)
    assert TABLE in _tables(engine)

"""Migration 089: the table of the names and devices each account signs in with."""
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command

from tests._migration_helpers import alembic_db_at

REVISION = "089_an_account_remembers_how_it_signs_in"
PREVIOUS = "088_a_slow_device_is_set_aside"
TABLE = "account_sign_ins"


@pytest.fixture
def alembic_db(workspace_tmp_path, monkeypatch):
    with alembic_db_at(PREVIOUS, Path(workspace_tmp_path), monkeypatch) as (cfg, engine):
        with engine.begin() as conn:
            conn.execute(sa.text(f"DROP TABLE {TABLE}"))
        yield cfg, engine


def _tables(engine) -> set[str]:
    engine.dispose()
    return set(sa.inspect(engine).get_table_names())


def test_upgrade_creates_what_the_model_describes(alembic_db):
    from models.portal.account_sign_in import AccountSignIn

    cfg, engine = alembic_db
    assert TABLE not in _tables(engine)

    command.upgrade(cfg, REVISION)

    assert TABLE in _tables(engine)
    inspector = sa.inspect(engine)
    built = {c["name"]: c["nullable"] for c in inspector.get_columns(TABLE)}
    assert built == {c.name: c.nullable for c in AccountSignIn.__table__.columns}
    assert [u["column_names"] for u in inspector.get_unique_constraints(TABLE)] == [
        ["user_id", "name", "device"],
    ]
    assert {tuple(i["column_names"]) for i in inspector.get_indexes(TABLE)} == {("user_id",), ("name",)}
    assert inspector.get_foreign_keys(TABLE)[0]["options"] == {"ondelete": "CASCADE"}


def test_downgrade_drops_it(alembic_db):
    cfg, engine = alembic_db
    command.upgrade(cfg, REVISION)

    command.downgrade(cfg, PREVIOUS)

    assert TABLE not in _tables(engine)

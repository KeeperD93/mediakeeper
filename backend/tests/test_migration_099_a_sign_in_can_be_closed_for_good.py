"""Migration 099: the sign-ins closed for good.

The database is built from the current models, which already hold the table: the round trip
downgrade → upgrade is what proves the migration adds it back.
"""
import pytest
import sqlalchemy as sa
from alembic import command

from tests._migration_helpers import alembic_db_at, postgres_db_at
from tests._postgres_database import needs_postgres

REVISION = "099_a_sign_in_can_be_closed_for_good"
PREVIOUS = "098_a_name_reset_before_the_update_stays_refused"
TABLE = "closed_sessions"


def _described(bind) -> tuple | None:
    inspector = sa.inspect(bind)
    if not inspector.has_table(TABLE):
        return None
    return (
        {column["name"]: (str(column["type"]), column["nullable"]) for column in inspector.get_columns(TABLE)},
        inspector.get_pk_constraint(TABLE)["constrained_columns"],
        [(index["name"], index["column_names"]) for index in inspector.get_indexes(TABLE)],
    )


@pytest.fixture
def alembic_db(workspace_tmp_path, monkeypatch):
    with alembic_db_at(PREVIOUS, workspace_tmp_path, monkeypatch) as db:
        yield db


def test_the_table_goes_and_comes_back_as_the_model_describes_it(alembic_db):
    cfg, engine = alembic_db
    from_the_model = _described(engine)
    assert from_the_model[1:] == (["sid"], [("ix_closed_sessions_expires_at", ["expires_at"])])
    command.upgrade(cfg, REVISION)  # built from the models: nothing to add
    assert _described(engine) == from_the_model

    command.downgrade(cfg, PREVIOUS)
    assert _described(engine) is None

    command.upgrade(cfg, REVISION)
    assert _described(engine) == from_the_model


@needs_postgres
def test_the_same_on_the_database_of_production():
    cfg, run = postgres_db_at(PREVIOUS)
    from_the_model = run(_described)
    command.upgrade(cfg, REVISION)
    command.downgrade(cfg, PREVIOUS)
    assert run(_described) is None

    command.upgrade(cfg, REVISION)

    assert run(_described) == from_the_model

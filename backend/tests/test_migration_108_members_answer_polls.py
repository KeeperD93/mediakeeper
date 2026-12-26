"""Migration 108: the polls and their answers.

The database is built from the current models, which already hold everything: the round trip
downgrade → upgrade is what proves the migration adds it back. On SQLite, then on PostgreSQL.
"""
from datetime import UTC, datetime
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command

from models.portal.poll import Poll, PollAnswer
from tests._migration_helpers import alembic_db_at, postgres_db_at
from tests._postgres_database import needs_postgres

REVISION = "108_members_answer_polls"
PREVIOUS = "107_the_past_waits_to_be_recalculated"
TABLES = ("polls", "poll_answers")
POLL = {
    "id": 1, "question": "Test ?", "options": ["A", "B"], "free_text": False, "multiple": False, "anonymous": True,
    "results_visible": True, "names_visible": False, "audience": "everyone", "ends_at": datetime(2027, 1, 1, tzinfo=UTC),
}


@pytest.fixture(params=["sqlite", pytest.param("postgresql", marks=needs_postgres)])
def alembic_db(request, workspace_tmp_path, monkeypatch):
    """The Alembic config, and what runs a function on a connection."""
    if request.param == "postgresql":
        yield postgres_db_at(PREVIOUS)
        return
    with alembic_db_at(PREVIOUS, Path(workspace_tmp_path), monkeypatch) as (cfg, engine):
        def run(step):
            with engine.begin() as conn:
                if conn.dialect.name == "sqlite":
                    conn.exec_driver_sql("PRAGMA foreign_keys = ON")
                return step(conn)
        yield cfg, run


@pytest.fixture
def migrated(alembic_db):
    """The two tables, made by the migration and not by the models, with two members and a poll."""
    cfg, run = alembic_db
    command.upgrade(cfg, REVISION)
    command.downgrade(cfg, PREVIOUS)
    command.upgrade(cfg, REVISION)
    for number, name in ((1, "alice"), (2, "bob")):
        run(lambda conn, number=number, name=name: conn.execute(sa.text(
            "INSERT INTO users (id, username, hashed_password, is_active, must_change_password)"
            f" VALUES ({number}, '{name}', 'x', true, false)"
        )))
    run(lambda conn: conn.execute(sa.insert(Poll).values(POLL | {"author_id": 2})))
    return run


def _described(conn) -> list[tuple]:
    inspector = sa.inspect(conn)
    return [(
        {column["name"]: (str(column["type"]), column["nullable"]) for column in inspector.get_columns(table)},
        [(one["name"], one["column_names"]) for one in inspector.get_unique_constraints(table)],
        sorted((one["name"], tuple(one["column_names"])) for one in inspector.get_indexes(table)),
        sorted(one["name"] for one in inspector.get_check_constraints(table)),
        sorted((key["constrained_columns"][0], key["referred_table"], key["options"].get("ondelete")) for key in inspector.get_foreign_keys(table)),
        inspector.get_pk_constraint(table)["constrained_columns"],
    ) for table in TABLES]


def test_the_tables_go_and_come_back_as_the_models_describe_them(alembic_db):
    cfg, run = alembic_db
    described = run(_described)
    command.upgrade(cfg, REVISION)  # built from the models: nothing to add
    assert run(_described) == described

    command.downgrade(cfg, PREVIOUS)
    assert not run(lambda conn: [table for table in TABLES if sa.inspect(conn).has_table(table)])

    command.upgrade(cfg, REVISION)
    assert run(_described) == described


@pytest.mark.parametrize("wrong", [{"names_visible": True}, {"audience": "friends"}])
def test_a_poll_that_contradicts_itself_is_not_stored(migrated, wrong):
    with pytest.raises(sa.exc.IntegrityError):
        migrated(lambda conn: conn.execute(sa.insert(Poll).values(POLL | {"id": 2} | wrong)))


def test_a_row_never_holds_both_an_answer_and_the_proof_of_a_device(migrated):
    def answer(**columns):
        migrated(lambda conn: conn.execute(sa.insert(PollAnswer).values(poll_id=1, user_id=1, **columns)))

    with pytest.raises(sa.exc.IntegrityError):
        answer(value={"picks": [0]}, proof="x" * 64)
    answer(value=None, proof="x" * 64)  # ``None`` is no answer, not the JSON word ``null``
    with pytest.raises(sa.exc.IntegrityError):
        answer(value={"picks": [0]})  # one row for each member


def test_an_answer_outlives_its_author_and_leaves_with_its_poll(migrated):
    migrated(lambda conn: conn.execute(sa.insert(PollAnswer).values(poll_id=1, user_id=1, value={"picks": [0]})))
    migrated(lambda conn: conn.execute(sa.text("DELETE FROM users")))
    assert migrated(lambda conn: conn.execute(sa.select(PollAnswer.user_id, PollAnswer.value)).all()) == [(None, {"picks": [0]})]
    assert migrated(lambda conn: conn.scalar(sa.select(Poll.author_id))) is None

    migrated(lambda conn: conn.execute(sa.text("DELETE FROM polls")))
    assert migrated(lambda conn: conn.scalar(sa.select(sa.func.count()).select_from(PollAnswer))) == 0

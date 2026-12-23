"""Migration 077: a staff account holds the name it picked, like anyone else.

Bootstraps a fresh database from the current metadata, stamps it at 076, then
runs the 077 upgrade, its downgrade and the upgrade again, with a staff account
whose name nobody else reads, one whose name a member reads the same way, the
member who gives it back, two staff accounts that share a name, and two more, the
older one removed since. Once on SQLite, once on PostgreSQL, which alone checks the
type of a parameter.
"""
from __future__ import annotations

from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command

from services.portal.display_name_text import display_name_key, display_name_skeleton
from tests._migration_helpers import alembic_db_at, postgres_db_at
from tests._postgres_database import needs_postgres

REVISION = "077_staff_hold_their_name"
PREVIOUS = "076_staff_owe_a_public_name"

(
    STAFF_ALONE, STAFF_SHARED, MEMBER_SHARED, MEMBER_OWN, STAFF_FIRST, STAFF_SECOND, STAFF_SIGN, MEMBER_SIGN,
    STAFF_GONE, STAFF_IN_OFFICE,
) = range(1, 11)
# (user id, role, stored name) — the keys start empty, as before the migration.
CASES = [
    (STAFF_ALONE, "admin", "Olivia"),
    (STAFF_SHARED, "admin", "Alice"),
    (MEMBER_SHARED, "viewer", "Aİice"),  # reads as "Alice", dotted capital I
    (MEMBER_OWN, "viewer", "Bob"),
    (STAFF_FIRST, "admin", "Zo\u00e9"),
    (STAFF_SECOND, "admin", "ZO\u00c9"),  # one name, which lower() of the published version took for two
    (STAFF_SIGN, "admin", "\U0001f3ac"),  # no letter: it reads as nothing, like the next one
    (MEMBER_SIGN, "viewer", "\U0001f389"),
    (STAFF_GONE, "admin", "\u00c9lodie"),
    (STAFF_IN_OFFICE, "admin", "\u00e9lodie"),
]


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


def _seed(conn) -> None:
    for uid, role, stored in CASES:
        conn.execute(
            sa.text(
                "INSERT INTO users (id, username, hashed_password, is_active, "
                "must_change_password) VALUES (:id, :login, 'x', :active, :owes)"
            ),
            {"id": uid, "login": f"user{uid}_signin", "active": True, "owes": False},
        )
        # Members hold their keys already; staff columns start empty.
        holds = role != "admin"
        key = display_name_key(stored) if holds else None
        skeleton = display_name_skeleton(stored) or None if holds else None
        conn.execute(
            sa.text(
                "INSERT INTO user_profiles (user_id, display_name, role, account_active, "
                "display_name_must_set, display_name_key, display_name_skeleton) "
                "VALUES (:uid, :name, :role, :active, :owes, :key, :skeleton)"
            ),
            {
                "uid": uid, "name": stored, "role": role, "active": uid != STAFF_GONE, "owes": False,
                "key": key, "skeleton": skeleton,
            },
        )


def _state(conn) -> dict[int, tuple[bool, str | None]]:
    rows = conn.execute(sa.text(
        "SELECT user_id, display_name_must_set, display_name_key "
        "FROM user_profiles ORDER BY user_id"
    )).all()
    return {uid: (bool(owed), key) for uid, owed, key in rows}


def test_upgrade_hands_each_staff_name_to_its_holder(alembic_db):
    cfg, run = alembic_db
    run(_seed)

    command.upgrade(cfg, REVISION)

    state = run(_state)
    # The staff accounts now hold their name.
    assert state[STAFF_ALONE] == (False, display_name_key("Olivia"))
    assert state[STAFF_SHARED] == (False, display_name_key("Alice"))
    # The member who read the same gives it back and owes a name again.
    assert state[MEMBER_SHARED] == (True, None)
    # A member of their own name is left alone.
    assert state[MEMBER_OWN] == (False, display_name_key("Bob"))
    # Of two staff accounts with one name, the older one holds it.
    assert state[STAFF_FIRST] == (False, display_name_key("Zo\u00e9"))
    assert state[STAFF_SECOND] == (True, None)
    # Unless it was removed: the one in office does not lose its name to it.
    assert state[STAFF_GONE] == (True, None)
    assert state[STAFF_IN_OFFICE] == (False, display_name_key("\u00e9lodie"))
    # Two names without a letter read as nothing: neither is taken for the other.
    assert state[STAFF_SIGN] == (False, display_name_key("\U0001f3ac"))
    assert state[MEMBER_SIGN] == (False, display_name_key("\U0001f389"))


def test_downgrade_frees_the_staff_names_and_upgrade_takes_them_again(alembic_db):
    cfg, run = alembic_db
    run(_seed)
    command.upgrade(cfg, REVISION)

    command.downgrade(cfg, PREVIOUS)
    freed = run(_state)
    assert freed[STAFF_ALONE] == (False, None)
    assert freed[STAFF_SHARED] == (False, None)
    # The member sent back to « must choose » stays so: their name was handed over.
    assert freed[MEMBER_SHARED] == (True, None)

    command.upgrade(cfg, REVISION)
    assert run(_state)[STAFF_ALONE] == (False, display_name_key("Olivia"))

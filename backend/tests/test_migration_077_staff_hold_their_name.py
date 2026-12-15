"""Migration 077: a staff account holds the name it picked, like anyone else.

Bootstraps a fresh SQLite DB from the current metadata, stamps it at 076, then
runs the 077 upgrade, its downgrade and the upgrade again, with a staff account
whose name nobody else reads, one whose name a member reads the same way, and
the member who gives it back.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config

from models.base import Base
from services.portal.display_name_text import display_name_key, display_name_skeleton

BACKEND_ROOT = Path(__file__).resolve().parents[1]
REVISION = "077_staff_hold_their_name"
PREVIOUS = "076_staff_owe_a_public_name"

STAFF_ALONE, STAFF_SHARED, MEMBER_SHARED, MEMBER_OWN = 1, 2, 3, 4
# (user id, role, stored name) — the keys start empty, as before the migration.
CASES = [
    (STAFF_ALONE, "admin", "Olivia"),
    (STAFF_SHARED, "admin", "Alice"),
    (MEMBER_SHARED, "viewer", "Aİice"),  # reads as "Alice", dotted capital I
    (MEMBER_OWN, "viewer", "Bob"),
]


@pytest.fixture
def alembic_db(workspace_tmp_path, monkeypatch):
    backend_str = str(BACKEND_ROOT)
    added = backend_str not in sys.path
    if added:
        sys.path.insert(0, backend_str)
    db_path = Path(workspace_tmp_path) / "alembic_077.sqlite"
    sync_url = f"sqlite:///{db_path.as_posix()}"
    engine = sa.create_engine(sync_url, future=True)
    Base.metadata.create_all(engine)
    monkeypatch.setenv("DATABASE_URL", sync_url)
    cfg = Config(str(BACKEND_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
    command.stamp(cfg, PREVIOUS)
    try:
        yield cfg, engine
    finally:
        engine.dispose()
        if added:
            sys.path.remove(backend_str)


def _seed(engine) -> None:
    with engine.begin() as conn:
        for uid, role, stored in CASES:
            conn.execute(
                sa.text(
                    "INSERT INTO users (id, username, hashed_password, is_active, "
                    "must_change_password) VALUES (:id, :login, 'x', 1, 0)"
                ),
                {"id": uid, "login": f"user{uid}_signin"},
            )
            # Members hold their keys already; staff columns start empty.
            holds = role != "admin"
            key = display_name_key(stored) if holds else None
            skeleton = display_name_skeleton(stored) if holds else None
            conn.execute(
                sa.text(
                    "INSERT INTO user_profiles (user_id, display_name, role, "
                    "display_name_must_set, display_name_key, display_name_skeleton) "
                    "VALUES (:uid, :name, :role, 0, :key, :skeleton)"
                ),
                {
                    "uid": uid, "name": stored, "role": role,
                    "key": key, "skeleton": skeleton,
                },
            )


def _state(engine) -> dict[int, tuple[bool, str | None]]:
    with engine.connect() as conn:
        rows = conn.execute(sa.text(
            "SELECT user_id, display_name_must_set, display_name_key "
            "FROM user_profiles ORDER BY user_id"
        )).all()
    return {uid: (bool(owed), key) for uid, owed, key in rows}


def test_upgrade_hands_each_staff_name_to_its_holder(alembic_db):
    cfg, engine = alembic_db
    _seed(engine)

    command.upgrade(cfg, REVISION)

    state = _state(engine)
    # The staff accounts now hold their name.
    assert state[STAFF_ALONE] == (False, display_name_key("Olivia"))
    assert state[STAFF_SHARED] == (False, display_name_key("Alice"))
    # The member who read the same gives it back and owes a name again.
    assert state[MEMBER_SHARED] == (True, None)
    # A member of their own name is left alone.
    assert state[MEMBER_OWN] == (False, display_name_key("Bob"))


def test_downgrade_frees_the_staff_names_and_upgrade_takes_them_again(alembic_db):
    cfg, engine = alembic_db
    _seed(engine)
    command.upgrade(cfg, REVISION)

    command.downgrade(cfg, PREVIOUS)
    freed = _state(engine)
    assert freed[STAFF_ALONE] == (False, None)
    assert freed[STAFF_SHARED] == (False, None)
    # The member sent back to « must choose » stays so: their name was handed over.
    assert freed[MEMBER_SHARED] == (True, None)

    command.upgrade(cfg, REVISION)
    assert _state(engine)[STAFF_ALONE] == (False, display_name_key("Olivia"))

"""Migration 076: staff profiles that never picked a name go back to « must choose ».

Bootstraps a fresh SQLite DB from the current metadata, stamps it at 075, then
runs the 076 upgrade, its downgrade and the upgrade again, with one profile per
case: a staff account holding its sign-in name, the same with digits appended by
the collision resolver, a staff account that picked a name, and a member.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config

from models.base import Base

BACKEND_ROOT = Path(__file__).resolve().parents[1]
REVISION = "076_staff_owe_a_public_name"
PREVIOUS = "075_xp_boost_title_criteria"

# (user id, sign-in name, role, stored name, confirmed a name, owes one after upgrade)
CASES = [
    (1, "alice_signin", "admin", "alice_signin", False, True),
    (2, "bob_signin", "admin", "bob_signin2", False, True),  # digits from a collision
    (3, "carol_signin", "admin", "Carol", False, False),  # a name of their own
    (4, "dave_signin", "admin", "dave_signin", True, False),  # picked their sign-in name
    (5, "erin_signin", "viewer", "erin_signin", False, False),  # a member, left alone
]


@pytest.fixture
def alembic_db(workspace_tmp_path, monkeypatch):
    backend_str = str(BACKEND_ROOT)
    added = backend_str not in sys.path
    if added:
        sys.path.insert(0, backend_str)
    db_path = Path(workspace_tmp_path) / "alembic_076.sqlite"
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
        for uid, login, role, stored, confirmed, _owed in CASES:
            conn.execute(
                sa.text(
                    "INSERT INTO users (id, username, hashed_password, is_active, "
                    "must_change_password) VALUES (:id, :login, 'x', 1, 0)"
                ),
                {"id": uid, "login": login},
            )
            conn.execute(
                sa.text(
                    "INSERT INTO user_profiles (user_id, display_name, role, "
                    "display_name_must_set, display_name_changed_at) "
                    "VALUES (:uid, :name, :role, 0, :changed)"
                ),
                {
                    "uid": uid, "name": stored, "role": role,
                    "changed": "2026-01-01 00:00:00" if confirmed else None,
                },
            )


def _owes_a_name(engine) -> dict[int, bool]:
    with engine.connect() as conn:
        rows = conn.execute(sa.text(
            "SELECT user_id, display_name_must_set FROM user_profiles ORDER BY user_id"
        )).all()
    return {uid: bool(flag) for uid, flag in rows}


def _stored_names(engine) -> dict[int, str]:
    with engine.connect() as conn:
        rows = conn.execute(sa.text(
            "SELECT user_id, display_name FROM user_profiles ORDER BY user_id"
        )).all()
    return dict(rows)


def test_upgrade_moves_only_staff_who_never_picked_their_name(alembic_db):
    cfg, engine = alembic_db
    _seed(engine)
    before = _stored_names(engine)

    command.upgrade(cfg, REVISION)

    assert _owes_a_name(engine) == {uid: owed for uid, _l, _r, _s, _c, owed in CASES}
    # Nothing is rewritten: only the flag moves, so a downgrade loses no name.
    assert _stored_names(engine) == before


def test_downgrade_hands_the_flag_back_and_upgrade_moves_it_again(alembic_db):
    cfg, engine = alembic_db
    _seed(engine)
    command.upgrade(cfg, REVISION)

    command.downgrade(cfg, PREVIOUS)
    assert _owes_a_name(engine) == {uid: False for uid, *_rest in CASES}

    command.upgrade(cfg, REVISION)
    assert _owes_a_name(engine) == {uid: owed for uid, _l, _r, _s, _c, owed in CASES}

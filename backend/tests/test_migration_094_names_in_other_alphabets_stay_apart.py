"""Migration 094: the stored skeletons keep the letters no Latin one reads.

Names of several alphabets, once from a database already sorted by 072 with the
older skeletons, once from the published version, whose names 072 sorts first.
"""
from __future__ import annotations

from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command

from services.portal.display_name_text import (
    display_name_key,
    display_name_skeleton,
    plain_letters,
)
from tests._migration_helpers import alembic_db_at

REVISION = "094_names_in_other_alphabets_stay_apart"
PREVIOUS = "090_a_title_can_be_marked_adult_by_hand"
# Names the older skeleton took for one another, by alphabet, then Latin ones.
NAMES = [
    "\u041c\u0438\u0448\u0430", "\u041c\u0438\u043b\u0430", "\u0414\u0438\u043c\u0430",  # Misha, Mila, Dima
    "\u041f\u0430\u0448\u0430", "\u0414\u0430\u0448\u0430", "\u041b\u044e\u0434\u043c\u0438\u043b\u0430",  # Pasha, Dasha, Lyudmila
    "\u041a\u0430\u0442\u044f", "Kat",  # Katya
    "\u0645\u062d\u0645\u062f", "\u0639\u0644\u064a",  # Mohammed, Ali
    "\u05d3\u05e0\u05d9\u05d0\u05dc", "\u05e0\u05d5\u05e2\u05d4",  # Daniel, Noa
    "\u0e2a\u0e38\u0e14\u0e32", "\u0e21\u0e32\u0e25\u0e35", "\u0e21\u0e32\u0e25\u0e32",  # Suda, Mali, Mala
    "\u674e\u5a1c", "\u738b\u4f1f",  # Li Na, Wang Wei
    "\u0420\u0438\u043d\u043d\u0430", "Alice", "\u0141ukasz", "R\u0416n",  # an r and an n once the others go
]


def _older_skeleton(name: str) -> str | None:
    return plain_letters(name).replace("rn", "m").translate(str.maketrans("l10", "iio")) or None


def _add(conn, user_id: int, name: str, *, skeleton: bool, owes: bool = False) -> None:
    conn.execute(sa.text(
        "INSERT INTO users (id, username, hashed_password, is_active, must_change_password) "
        "VALUES (:id, :login, 'x', 1, 0)"
    ), {"id": user_id, "login": f"login{user_id}"})
    held = skeleton and not owes
    columns = ", display_name_key, display_name_skeleton" if skeleton else ""
    values = ", :key, :skeleton" if skeleton else ""
    conn.execute(sa.text(
        "INSERT INTO user_profiles (user_id, display_name, display_name_must_set, role, "
        f"display_name_changed_at{columns}) VALUES (:id, :name, :owes, 'viewer', :day{values})"
    ), {
        "id": user_id, "name": name, "owes": owes, "day": f"2026-10-{user_id:02}",
        **({"key": display_name_key(name) if held else None,
            "skeleton": _older_skeleton(name) if held else None} if skeleton else {}),
    })


def _profiles(engine) -> dict[str, tuple]:
    with engine.connect() as conn:
        rows = conn.execute(sa.text(
            "SELECT display_name, display_name_must_set, display_name_key, display_name_skeleton "
            "FROM user_profiles ORDER BY user_id"
        )).all()
    return {name: (bool(owes), key, skeleton) for name, owes, key, skeleton in rows}


def _expected(skeleton_of) -> dict[str, tuple]:
    return {name: (False, display_name_key(name), skeleton_of(name) or None) for name in NAMES}


@pytest.fixture
def sorted_already(workspace_tmp_path, monkeypatch):
    with alembic_db_at(PREVIOUS, Path(workspace_tmp_path), monkeypatch) as (cfg, engine):
        with engine.begin() as conn:
            for user_id, name in enumerate(NAMES, start=1):
                _add(conn, user_id, name, skeleton=True)
            _add(conn, 28, "Reset", skeleton=True, owes=True)
        yield cfg, engine


def test_the_names_of_the_list_were_taken_for_one_another():
    older = {_older_skeleton(name) for name in NAMES}
    assert len(older) < len(NAMES) - 8
    assert len({display_name_skeleton(name) for name in NAMES}) == len(NAMES)


def test_only_the_skeletons_change_and_twice_is_as_good_as_once(sorted_already):
    cfg, engine = sorted_already
    owing = {"Reset": (True, None, None)}
    for _ in range(2):
        command.upgrade(cfg, REVISION)
        assert _profiles(engine) == _expected(display_name_skeleton) | owing
        command.stamp(cfg, PREVIOUS)


def test_downgrade_puts_the_older_skeletons_back(sorted_already):
    cfg, engine = sorted_already
    before = _profiles(engine)
    command.upgrade(cfg, REVISION)
    assert _profiles(engine) != before
    command.downgrade(cfg, PREVIOUS)
    assert _profiles(engine) == before


def test_from_the_published_version_nobody_is_sent_back(workspace_tmp_path, monkeypatch):
    with alembic_db_at("071_help_seed_rewrite", Path(workspace_tmp_path), monkeypatch) as (cfg, engine):
        with engine.begin() as conn:
            for index in ("uq_user_profiles_display_name_key", "ix_user_profiles_display_name_skeleton"):
                conn.execute(sa.text(f"DROP INDEX {index}"))
            for column in ("display_name_key", "display_name_skeleton"):
                conn.execute(sa.text(f"ALTER TABLE user_profiles DROP COLUMN {column}"))
            for user_id, name in enumerate(NAMES, start=1):
                _add(conn, user_id, name, skeleton=False)

        for before, after in (
            ("071_help_seed_rewrite", "072_display_name_keys"),
            ("076_staff_owe_a_public_name", "077_staff_hold_their_name"),
            (PREVIOUS, REVISION),
        ):
            command.stamp(cfg, before)
            command.upgrade(cfg, after)

        assert _profiles(engine) == _expected(display_name_skeleton)

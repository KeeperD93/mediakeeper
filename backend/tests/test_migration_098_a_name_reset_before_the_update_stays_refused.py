"""Migration 098: a name reset before the update stays refused after it.

Bootstraps a fresh database from the current metadata, stamps it at 097, then runs the 098
upgrade, its downgrade and the upgrade again, with one profile per case. Once on SQLite,
once on PostgreSQL, which alone checks the type of a parameter.
"""
from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command

from models.portal.audit import AdminAuditLog
from models.portal.profile import UserProfile
from models.user import User
from tests._migration_helpers import alembic_db_at, postgres_db_at
from tests._postgres_database import needs_postgres

REVISION = "098_a_name_reset_before_the_update_stays_refused"
PREVIOUS = "097_a_right_password_spares_the_address"

FIRST = datetime(2026, 1, 1, tzinfo=UTC)
SECOND = datetime(2026, 3, 1, tzinfo=UTC)
PICKED = datetime(2026, 2, 1, tzinfo=UTC)
RESET = "user.display_name_reset"

STAFF, TWICE, MEMBER, NEVER_RESET, PICKED_SINCE, PICKED_BEFORE, OTHER_ACTION, HELD = range(1, 9)
# user id: (role, owes a name, date of the name, what the journal says of them), then the date expected
CASES = {
    STAFF: (("admin", True, None, [(RESET, FIRST)]), FIRST),
    TWICE: (("admin", True, None, [(RESET, FIRST), (RESET, SECOND)]), SECOND),
    MEMBER: (("viewer", True, None, [(RESET, FIRST)]), None),  # Holds a provisional name: refused anyway.
    NEVER_RESET: (("admin", True, None, []), None),  # A name to confirm: theirs to keep.
    PICKED_SINCE: (("admin", False, PICKED, [(RESET, FIRST)]), PICKED),
    PICKED_BEFORE: (("admin", True, PICKED, [(RESET, SECOND)]), PICKED),  # Refused already.
    OTHER_ACTION: (("admin", True, None, [("user.role_changed", FIRST)]), None),
    HELD: (("admin", False, None, [(RESET, FIRST)]), None),  # A date would lock it for six months.
}
EXPECTED = {uid: expected for uid, (_, expected) in CASES.items()}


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
    for uid, ((role, owes, changed, journal), _) in CASES.items():
        conn.execute(sa.insert(User).values(id=uid, username=f"user{uid}", hashed_password="x"))
        conn.execute(sa.insert(UserProfile).values(
            id=100 - uid, user_id=uid, display_name=f"user{uid}", role=role,  # Two numbers never to mix up.
            display_name_must_set=owes, display_name_changed_at=changed,
        ))
        for action, at in journal:
            conn.execute(sa.insert(AdminAuditLog).values(target_user_id=uid, action=action, created_at=at))


def _dates(conn) -> dict[int, datetime | None]:
    rows = conn.execute(sa.select(UserProfile.user_id, UserProfile.display_name_changed_at)).all()
    # SQLite gives a date back without its zone.
    return {uid: at and at.replace(tzinfo=UTC) for uid, at in rows}


def test_upgrade_dates_only_the_names_reset_and_not_picked_since(alembic_db):
    cfg, run = alembic_db
    run(_seed)

    command.upgrade(cfg, REVISION)

    assert run(_dates) == EXPECTED


def test_downgrade_takes_back_only_its_own_dates_and_upgrade_gives_them_again(alembic_db):
    cfg, run = alembic_db
    run(_seed)
    command.upgrade(cfg, REVISION)

    command.downgrade(cfg, PREVIOUS)
    assert run(_dates) == {uid: changed for uid, ((_, _, changed, _), _) in CASES.items()}

    command.upgrade(cfg, REVISION)
    assert run(_dates) == EXPECTED

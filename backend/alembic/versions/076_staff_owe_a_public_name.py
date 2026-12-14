"""Staff accounts owe a public name like everyone else

A staff account provisioned before this change stored its sign-in name as its
display name, without its owner ever picking it: every portal surface then had
to spot that case and hide it, and three surfaces added since forgot to. The
rule moves into the data instead. Each staff profile whose stored name is the
sign-in name — or the sign-in name followed by digits, which the collision
resolver appends — and who never confirmed a name goes back to « must choose »:
every surface then renders the generated pseudo beside its badge, with no rule
to remember. A staff account that did pick a name keeps it, its sign-in name
included if that is what it chose.

Nothing is deleted: only the flag moves, so the stored name stays as it is and
downgrade puts the flag back for the profiles this migration touched. Offline
(``--sql``), nothing renders: picking the rows needs to read them.

Revision ID: 076_staff_owe_a_public_name
Revises: 075_xp_boost_title_criteria
Create Date: 2026-12-14
"""
import sqlalchemy as sa
from alembic import context, op

revision = "076_staff_owe_a_public_name"
down_revision = "075_xp_boost_title_criteria"
branch_labels = None
depends_on = None

_ROLE_ADMIN = "admin"
_DIGITS = "0123456789"


def _is_login_derived(name: str | None, login: str | None) -> bool:
    """``name`` is ``login``, or ``login`` followed by digits (« alice », « alice2 »)."""
    stored = (name or "").strip().casefold()
    base = (login or "").strip().casefold()
    if not stored or not base:
        return False
    if not stored.startswith(base):
        return False
    return stored[len(base):].strip(_DIGITS) == ""


def _staff_rows(bind) -> list[tuple[int, str | None, str | None]]:
    """Staff profiles that never confirmed a name: id, stored name, sign-in name."""
    return list(bind.execute(sa.text(
        "SELECT p.id, p.display_name, u.username FROM user_profiles p "
        "JOIN users u ON u.id = p.user_id "
        "WHERE p.role = :role AND p.display_name_changed_at IS NULL"
    ), {"role": _ROLE_ADMIN}).fetchall())


def upgrade() -> None:
    if context.is_offline_mode():
        return
    bind = op.get_bind()
    moved = [
        pid for pid, name, login in _staff_rows(bind)
        if _is_login_derived(name, login)
    ]
    for pid in moved:
        bind.execute(
            sa.text(
                "UPDATE user_profiles SET display_name_must_set = :flag WHERE id = :id"
            ),
            {"flag": True, "id": pid},
        )


def downgrade() -> None:
    """Hand the flag back to the staff profiles the upgrade moved.

    Same reading as the upgrade: a staff profile that never confirmed a name and
    whose stored name is its sign-in name. A name picked since keeps its flag,
    its own ``display_name_changed_at`` being set by then.
    """
    if context.is_offline_mode():
        return
    bind = op.get_bind()
    for pid, name, login in _staff_rows(bind):
        if _is_login_derived(name, login):
            bind.execute(
                sa.text(
                    "UPDATE user_profiles SET display_name_must_set = :flag WHERE id = :id"
                ),
                {"flag": False, "id": pid},
            )

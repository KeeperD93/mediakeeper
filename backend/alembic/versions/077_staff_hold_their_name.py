"""A staff account holds the name it picked, like anyone else

Until now the comparison columns were left empty for a staff profile, so nobody
held its name: a member could take the very name an administrator shows, or one
that reads the same, and only the badge told them apart. The columns are now
filled for staff too, which hands the name to its holder.

Existing staff names are filled here. Where one collides with a member who holds
the same key or the same reading, the staff account takes it and the member goes
back to « must choose »: they pick a new one at the next visit and show a
provisional pseudo until then. Of two staff accounts with one name, the one still in
service keeps it, else the older one, and the other one chooses again. Downgrade
empties the staff columns, which frees those names; the members sent back to « must
choose » stay so, their own name having been handed over.

Offline (``--sql``), nothing renders: sorting the names needs the rows.

Revision ID: 077_staff_hold_their_name
Revises: 076_staff_owe_a_public_name
Create Date: 2026-12-14
"""
import sqlalchemy as sa
from alembic import context, op

revision = "077_staff_hold_their_name"
down_revision = "076_staff_owe_a_public_name"
branch_labels = None
depends_on = None

_ROLE_ADMIN = "admin"


def _rows(bind):
    """Profiles that hold a name: id, role, stored name, and both comparison keys. The
    accounts in service come first, to win a name they share with one that is not."""
    return list(bind.execute(sa.text(
        "SELECT id, role, display_name, display_name_key, display_name_skeleton "
        "FROM user_profiles WHERE display_name_must_set = :owed "
        "ORDER BY account_active DESC, id"
    ), {"owed": False}).fetchall())


def upgrade() -> None:
    if context.is_offline_mode():
        return
    # Imported only here: a fresh install runs no profile row through this.
    from services.portal.display_name_text import (
        display_name_key,
        display_name_skeleton,
    )

    bind = op.get_bind()
    rows = _rows(bind)
    taken_keys = {r[3] for r in rows if r[1] != _ROLE_ADMIN and r[3]}
    taken_skeletons = {r[4] for r in rows if r[1] != _ROLE_ADMIN and r[4]}
    staff_keys: set[str] = set()

    for pid, role, name, _key, _skeleton in rows:
        if role != _ROLE_ADMIN:
            continue
        key = display_name_key(name or "") or None
        skeleton = display_name_skeleton(name or "") or None
        if not key:
            continue
        # The unique index refuses a second one. LOWER, which told names apart before 072, knows
        # A to Z only.
        if key in staff_keys:
            bind.execute(
                sa.text("UPDATE user_profiles SET display_name_must_set = :owed WHERE id = :id"),
                {"owed": True, "id": pid},
            )
            continue
        staff_keys.add(key)
        # The staff account takes its name; whoever read the same gives it back.
        if key in taken_keys or (skeleton and skeleton in taken_skeletons):
            bind.execute(sa.text(
                "UPDATE user_profiles SET display_name_must_set = :owed, "
                "display_name_key = NULL, display_name_skeleton = NULL "
                "WHERE role <> :role AND display_name_must_set = :held AND ("
                "display_name_key = :key OR display_name_skeleton = :skeleton)"
            ), {
                "owed": True, "held": False, "role": _ROLE_ADMIN,
                "key": key, "skeleton": skeleton,
            })
        bind.execute(
            sa.text(
                "UPDATE user_profiles SET display_name_key = :key, "
                "display_name_skeleton = :skeleton WHERE id = :id"
            ),
            {"key": key, "skeleton": skeleton, "id": pid},
        )
        taken_keys.add(key)
        if skeleton:
            taken_skeletons.add(skeleton)


def downgrade() -> None:
    """Empty the comparison columns of the staff profiles, which frees their names."""
    if context.is_offline_mode():
        return
    op.get_bind().execute(
        sa.text(
            "UPDATE user_profiles SET display_name_key = NULL, "
            "display_name_skeleton = NULL WHERE role = :role"
        ),
        {"role": _ROLE_ADMIN},
    )

"""Two names in another alphabet stay two names

``display_name_skeleton``, what a name reads as, used to drop every letter it
could not read as a Latin one: Misha, Mila and Dima, in Cyrillic, all came down
to « ma », and the first member to pick one kept the others from theirs. The app
now keeps those letters. The skeletons already stored are computed again here
with the app's own function, for each member who holds a name, so that a copy is
still spotted.

No name changes and nobody goes back to « must choose »: only the comparison
column moves, and it is not unique. Running it twice changes nothing. Downgrade
puts the Latin letters and digits alone back, as the older code computes them.

Offline (``--sql``), nothing renders: reading the names needs the rows.

Revision ID: 094_names_in_other_alphabets_stay_apart
Revises: 090_a_title_can_be_marked_adult_by_hand
Create Date: 2026-12-22
"""
from collections.abc import Callable

import sqlalchemy as sa
from alembic import context, op

revision = "094_names_in_other_alphabets_stay_apart"
down_revision = "090_a_title_can_be_marked_adult_by_hand"
branch_labels = None
depends_on = None


def _compute_again(skeleton_of: Callable[[str, str], str]) -> None:
    """Store ``skeleton_of(name, stored skeleton)`` for each profile that holds a name."""
    bind = op.get_bind()
    rows = bind.execute(sa.text(
        "SELECT id, display_name, display_name_skeleton FROM user_profiles "
        "WHERE display_name_key IS NOT NULL ORDER BY id"
    )).fetchall()
    for pid, name, stored in rows:
        skeleton = skeleton_of(name or "", stored or "") or None
        if skeleton != stored:
            bind.execute(
                sa.text("UPDATE user_profiles SET display_name_skeleton = :skeleton WHERE id = :id"),
                {"skeleton": skeleton, "id": pid},
            )


def upgrade() -> None:
    if context.is_offline_mode():
        return
    from services.portal.display_name_text import display_name_skeleton

    _compute_again(lambda name, _stored: display_name_skeleton(name))


def downgrade() -> None:
    if context.is_offline_mode():
        return
    # Dropping the other letters can bring an r and an n side by side: the older code
    # reads them as an m.
    _compute_again(lambda _name, stored: "".join(filter(str.isascii, stored)).replace("rn", "m"))

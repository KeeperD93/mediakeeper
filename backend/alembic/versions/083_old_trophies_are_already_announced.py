"""Trophies unlocked before the bell knew about them count as announced

The unlock row has always carried a ``notified`` flag, set to false when the
trophy is won and read by nobody: the bell was never told. Now that it is, the
flag is what the bell has already said — and every trophy won before today
would read as never announced, so the first run would empty the whole trophy
wall onto the bell of every member at once.

They are marked as announced here. Only the trophies won from now on reach the
bell.

Revision ID: 083_old_trophies_are_already_announced
Revises: 082_a_member_picks_what_tells_them
Create Date: 2026-12-21
"""
import sqlalchemy as sa
from alembic import op

revision = "083_old_trophies_are_already_announced"
down_revision = "082_a_member_picks_what_tells_them"
branch_labels = None
depends_on = None

_rows = sa.table(
    "user_achievements",
    sa.column("unlocked", sa.Boolean),
    sa.column("notified", sa.Boolean),
)


def upgrade() -> None:
    op.execute(_rows.update().where(_rows.c.unlocked.is_(True)).values(notified=True))


def downgrade() -> None:
    # The flag said nothing before this migration, so putting every unlocked
    # trophy back to "not announced" restores exactly what was there.
    op.execute(_rows.update().where(_rows.c.unlocked.is_(True)).values(notified=False))

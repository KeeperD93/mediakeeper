"""A recalculation can be undone

``full_recalc_undo`` keeps, for each member the last full recalculation of trophies and XP changed, what they had
before it and what it wrote: an administrator can take it back for thirty days. The line leaves with the account.

Nothing to fill in: only a recalculation writes there.

Revision ID: 108_a_recalculation_can_be_undone
Revises: 107_the_past_waits_to_be_recalculated
Create Date: 2026-12-26
"""
import sqlalchemy as sa
from alembic import op

revision = "108_a_recalculation_can_be_undone"
down_revision = "107_the_past_waits_to_be_recalculated"
branch_labels = None
depends_on = None

_TABLE = "full_recalc_undo"


def _is_there() -> bool:
    return sa.inspect(op.get_bind()).has_table(_TABLE)


def upgrade() -> None:
    # The test database is built from the models, which already hold it.
    if not _is_there():
        op.create_table(
            _TABLE,
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, autoincrement=False),
            sa.Column("as_of", sa.DateTime(timezone=True), nullable=False),
            sa.Column("written_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("xp_removed", sa.JSON(), nullable=False),
            sa.Column("xp_added", sa.JSON(), nullable=False),
            sa.Column("trophies", sa.JSON(), nullable=False),
            sa.Column("decorations", sa.JSON(), nullable=False),
        )


def downgrade() -> None:
    if _is_there():
        op.drop_table(_TABLE)

"""A member picks what tells them, so the bell stops speaking for everyone

Until now every notification reached every member: the bell showed them all and
nothing could be turned off. This table holds one row per account with the
choices that member moved away from the defaults — an untouched box stores
nothing, so a default changed later follows for everyone who never touched it.

One row per account (unique on the account), born on the first change, and
leaving with its account (CASCADE), being strictly personal.

Revision ID: 082_a_member_picks_what_tells_them
Revises: 081_a_play_remembers_its_library_id
Create Date: 2026-12-21
"""
import sqlalchemy as sa
from alembic import op

revision = "082_a_member_picks_what_tells_them"
down_revision = "081_a_play_remembers_its_library_id"
branch_labels = None
depends_on = None

TABLE = "user_notification_settings"
INDEX = "ix_user_notification_settings_user_id"


def upgrade() -> None:
    op.create_table(
        TABLE,
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("situations", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
    )
    # Unique: the choices of one account live on one row, and the reader asks
    # for them by account.
    op.create_index(INDEX, TABLE, ["user_id"], unique=True)


def downgrade() -> None:
    op.drop_index(INDEX, table_name=TABLE)
    op.drop_table(TABLE)

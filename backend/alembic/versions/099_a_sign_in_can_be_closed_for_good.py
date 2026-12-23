"""A sign-in can be closed for good, on its own

Signing out only took the cookies back from the browser that asked. A sign-in now has a
number, which all its cookies carry, and ``closed_sessions`` holds the numbers of those that
are over: the other sign-ins of the account go on.

A row names nobody. It goes once every cookie of that sign-in is past its end.

Revision ID: 099_a_sign_in_can_be_closed_for_good
Revises: 097_a_right_password_spares_the_address
Create Date: 2026-12-23
"""
import sqlalchemy as sa
from alembic import op

revision = "099_a_sign_in_can_be_closed_for_good"
down_revision = "097_a_right_password_spares_the_address"
branch_labels = None
depends_on = None

TABLE = "closed_sessions"


def _has_table() -> bool:
    return sa.inspect(op.get_bind()).has_table(TABLE)


def upgrade() -> None:
    # The test database is built from the models, which already hold it.
    if _has_table():
        return
    op.create_table(
        TABLE,
        sa.Column("sid", sa.String(length=32), primary_key=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_closed_sessions_expires_at", TABLE, ["expires_at"])


def downgrade() -> None:
    if _has_table():
        op.drop_table(TABLE)

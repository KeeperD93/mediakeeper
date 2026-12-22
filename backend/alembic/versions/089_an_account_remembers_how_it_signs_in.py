"""An account remembers the names and the devices it signs in with

An account is told when it is signed in to from a new device, and when tries
at its name are refused. The sign-in log served for both and falls short: it
holds the name typed and not the account, the administrator empties it, and a
member the media server renamed signs in under a name no account carries.

One row per account, name and device, without any address. It starts empty:
the first sign-in of each account fills it from what the log still says. A row
without a device stands for all those a password reset made strangers again.

Revision ID: 089_an_account_remembers_how_it_signs_in
Revises: 088_a_slow_device_is_set_aside
Create Date: 2026-12-22
"""
import sqlalchemy as sa
from alembic import op

revision = "089_an_account_remembers_how_it_signs_in"
down_revision = "088_a_slow_device_is_set_aside"
branch_labels = None
depends_on = None

TABLE = "account_sign_ins"


def upgrade() -> None:
    op.create_table(
        TABLE,
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("device", sa.String(120), nullable=True),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", "name", "device", name="uq_account_sign_ins"),
    )
    op.create_index("ix_account_sign_ins_user_id", TABLE, ["user_id"])
    op.create_index("ix_account_sign_ins_name", TABLE, ["name"])


def downgrade() -> None:
    op.drop_table(TABLE)

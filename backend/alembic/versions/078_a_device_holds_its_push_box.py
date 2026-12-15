"""A device holds its own push box, so the portal can reach it when closed

Until now a browser could be asked for permission, but nothing was kept: the
portal had no way to reach anyone once its tab was closed. This table holds one
box per account and per device — the push service's address and the two keys
the browser hands over to encrypt what we send it.

The address is unique: a browser that subscribes again updates its own row
rather than piling duplicates that would each get the same message. The rows
leave with their account (CASCADE), being strictly personal.

Revision ID: 078_a_device_holds_its_push_box
Revises: 077_staff_hold_their_name
Create Date: 2026-12-14
"""
import sqlalchemy as sa
from alembic import op

revision = "078_a_device_holds_its_push_box"
down_revision = "077_staff_hold_their_name"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "push_subscriptions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("endpoint", sa.String(length=500), nullable=False),
        sa.Column("p256dh", sa.String(length=140), nullable=False),
        sa.Column("auth", sa.String(length=40), nullable=False),
        sa.Column("device_label", sa.String(length=120), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=True,
        ),
        sa.Column(
            "last_seen_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=True,
        ),
        sa.Column("last_error_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("endpoint", name="uq_push_subscriptions_endpoint"),
    )
    op.create_index(
        "ix_push_subscriptions_user_id", "push_subscriptions", ["user_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_push_subscriptions_user_id", table_name="push_subscriptions")
    op.drop_table("push_subscriptions")

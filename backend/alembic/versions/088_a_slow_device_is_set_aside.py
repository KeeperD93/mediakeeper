"""A device whose service never finishes answering is set aside for a while

A push address is whatever the browser of a member hands over. One that keeps a
send open until its time runs out takes a place the other members' messages
wait for, so after a few in a row it is left alone for an hour.

One column counts them, the other says until when. Every device starts with
none, which is what was known of it.

Revision ID: 088_a_slow_device_is_set_aside
Revises: 087_news_and_releases_are_told_once
Create Date: 2026-12-22
"""
import sqlalchemy as sa
from alembic import op

revision = "088_a_slow_device_is_set_aside"
down_revision = "087_news_and_releases_are_told_once"
branch_labels = None
depends_on = None

TABLE = "push_subscriptions"


def upgrade() -> None:
    op.add_column(TABLE, sa.Column("timeouts", sa.Integer(), nullable=False, server_default="0"))
    op.add_column(TABLE, sa.Column("aside_until", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column(TABLE, "aside_until")
    op.drop_column(TABLE, "timeouts")

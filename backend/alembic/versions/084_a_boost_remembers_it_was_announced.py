"""A boost remembers it was announced, so the bell says it once

The bell now tells members when an XP boost starts. The check that spots a
boost whose window just opened runs on a timer, so without a mark it would
announce the same boost at every pass for as long as it runs.

The column holds when the announcement went out, and stays empty for a boost
nobody has been told about yet. Boosts already running when this ships are
left empty on purpose: their announcement goes out at the next pass, which is
what a member would expect of a boost in progress.

Revision ID: 084_a_boost_remembers_it_was_announced
Revises: 083_old_trophies_are_already_announced
Create Date: 2026-12-21
"""
import sqlalchemy as sa
from alembic import op

revision = "084_a_boost_remembers_it_was_announced"
down_revision = "083_old_trophies_are_already_announced"
branch_labels = None
depends_on = None

TABLE = "xp_boost_events"
COLUMN = "announced_at"


def upgrade() -> None:
    op.add_column(TABLE, sa.Column(COLUMN, sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column(TABLE, COLUMN)

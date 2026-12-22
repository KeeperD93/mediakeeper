"""A request remembers which seasons it already announced

The bell now tells a member when a season of a series they asked for lands in
the library, while the request as a whole stays open. The check runs on a
timer, so without a mark it would announce the same season at every pass.

The column holds the season numbers already told, and stays empty for a
request nobody has been told anything about yet. Requests open when this ships
are left empty on purpose: the first pass writes down the seasons already
there without announcing them, so nobody is handed a wall of seasons that
landed months ago.

Revision ID: 085_a_request_remembers_announced_seasons
Revises: 084_a_boost_remembers_it_was_announced
Create Date: 2026-12-21
"""
import sqlalchemy as sa
from alembic import op

revision = "085_a_request_remembers_announced_seasons"
down_revision = "084_a_boost_remembers_it_was_announced"
branch_labels = None
depends_on = None

TABLE = "media_requests"
COLUMN = "notified_seasons"


def upgrade() -> None:
    op.add_column(TABLE, sa.Column(COLUMN, sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column(TABLE, COLUMN)

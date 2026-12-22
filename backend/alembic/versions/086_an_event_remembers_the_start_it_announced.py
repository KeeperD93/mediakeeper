"""An event remembers the start time its room opening was announced for

The guests of an event are now told when its cinema room opens, a quarter of
an hour before the start. The check that spots an open room runs on a timer,
so without a mark it would tell them again at every pass until the start.

The column holds the start time that was announced, not a yes or no: an event
its creator moves to another hour stops matching, and its guests are told
again for the new one. Events already planned when this ships are left empty,
which is what they are — nobody has been told about them yet.

Revision ID: 086_an_event_remembers_the_start_it_announced
Revises: 085_a_request_remembers_announced_seasons
Create Date: 2026-12-22
"""
import sqlalchemy as sa
from alembic import op

revision = "086_an_event_remembers_the_start_it_announced"
down_revision = "085_a_request_remembers_announced_seasons"
branch_labels = None
depends_on = None

TABLE = "mk_events"
COLUMN = "announced_for"


def upgrade() -> None:
    op.add_column(TABLE, sa.Column(COLUMN, sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column(TABLE, COLUMN)

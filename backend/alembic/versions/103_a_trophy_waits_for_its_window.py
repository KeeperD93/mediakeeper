"""A trophy waits for the window that shows it

The "Trophy unlocked!" window opened on one page only, for five minutes, and each browser kept
what it had shown. It now opens on the whole portal, so the server keeps what it still has to
show, apart from ``notified``, which is what the bell has said.

Nothing is owed for the trophies already there: the column starts at false for them all, and a
step back then forth loses nothing but the windows not shown yet.

Revision ID: 103_a_trophy_waits_for_its_window
Revises: 102_help_a_visit_is_what_counts
Create Date: 2026-12-25
"""
import sqlalchemy as sa
from alembic import op

revision = "103_a_trophy_waits_for_its_window"
down_revision = "102_help_a_visit_is_what_counts"
branch_labels = None
depends_on = None

_TABLE = "user_achievements"
_COLUMN = "window_due"


def _is_there() -> bool:
    return _COLUMN in {column["name"] for column in sa.inspect(op.get_bind()).get_columns(_TABLE)}


def upgrade() -> None:
    # The test database is built from the models, which already hold it.
    if not _is_there():
        op.add_column(_TABLE, sa.Column(_COLUMN, sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    if _is_there():
        op.drop_column(_TABLE, _COLUMN)

"""A play remembers the file it played, so a recreated title finds its history

Renaming a folder makes the media server drop every title under it and add it
again under a new internal id, and the fresh identification sometimes renumbers
the special episodes on the way. The relink tool then pairs the history with the
library on the season and episode numbers, which that renumbering breaks.

The file name is what a folder rename never changes, so the collector now keeps
it on each play (``playback_sessions.file_name``) and the relink can pair on it.
Nullable with no backfill: the plays recorded before this stay empty — the
server cannot be asked for the path of an id it has already dropped — and the
relink keeps pairing those on the numbers, reporting what it is not sure of.

Revision ID: 080_a_play_remembers_its_file
Revises: 079_help_notifications_rewrite
Create Date: 2026-12-18
"""
import sqlalchemy as sa
from alembic import op

revision = "080_a_play_remembers_its_file"
down_revision = "079_help_notifications_rewrite"
branch_labels = None
depends_on = None

_TABLE = "playback_sessions"
_COLUMN = "file_name"


def _has_column(bind) -> bool:
    return _COLUMN in {c["name"] for c in sa.inspect(bind).get_columns(_TABLE)}


def upgrade() -> None:
    # The test database is built from the models, which already hold the column.
    if not _has_column(op.get_bind()):
        op.add_column(_TABLE, sa.Column(_COLUMN, sa.String(length=500), nullable=True))


def downgrade() -> None:
    if _has_column(op.get_bind()):
        op.drop_column(_TABLE, _COLUMN)

"""A play remembers its library's id, so a renamed library keeps its history

A play only kept the name of the library it came from. Renaming a library in
the media server rewrites that name in place, and the plays recorded before
the rename then stop belonging to it: an XP bonus limited to that library no
longer covers them, and the statistics can file them apart.

The id is already known when a play is recorded — the ancestry the collector
walks carries it — so both the plays and the titles counted as watched now
keep it beside the name, which stays the label everything displays.

Nullable with no backfill: a migration must not depend on the library cache,
whose names are exactly what a rename moves. The repair task stamps the rows
recorded before this one when it next runs, asking the media server itself.

Revision ID: 081_a_play_remembers_its_library_id
Revises: 080_a_play_remembers_its_file
Create Date: 2026-12-21
"""
import sqlalchemy as sa
from alembic import op

revision = "081_a_play_remembers_its_library_id"
down_revision = "080_a_play_remembers_its_file"
branch_labels = None
depends_on = None

_COLUMN = "library_id"
_TABLES = ("playback_sessions", "playback_completions")


def _has_column(bind, table: str) -> bool:
    return _COLUMN in {c["name"] for c in sa.inspect(bind).get_columns(table)}


def upgrade() -> None:
    # The test database is built from the models, which already hold the column.
    bind = op.get_bind()
    for table in _TABLES:
        if not _has_column(bind, table):
            op.add_column(table, sa.Column(_COLUMN, sa.String(length=100), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    for table in _TABLES:
        if _has_column(bind, table):
            op.drop_column(table, _COLUMN)

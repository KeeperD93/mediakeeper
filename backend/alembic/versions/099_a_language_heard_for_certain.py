"""A play recorded by an older version says whether its language was heard for certain

Those versions noted the language of the first track of the file, heard or not. When the file
holds no other language there is no doubt, and the trophies on languages keep such a play: the
library pass asks the media server once about each title, and writes the answer here
(``playback_sessions.language_certain``). Nullable with no backfill: empty until then.

Revision ID: 099_a_language_heard_for_certain
Revises: 098_a_name_reset_before_the_update_stays_refused
Create Date: 2026-12-23
"""
import sqlalchemy as sa
from alembic import op

revision = "099_a_language_heard_for_certain"
down_revision = "098_a_name_reset_before_the_update_stays_refused"
branch_labels = None
depends_on = None

_TABLE = "playback_sessions"
_COLUMN = "language_certain"


def _has_column(bind) -> bool:
    return _COLUMN in {c["name"] for c in sa.inspect(bind).get_columns(_TABLE)}


def upgrade() -> None:
    # The test database is built from the models, which already hold the column.
    if not _has_column(op.get_bind()):
        op.add_column(_TABLE, sa.Column(_COLUMN, sa.Boolean(), nullable=True))


def downgrade() -> None:
    if _has_column(op.get_bind()):
        op.drop_column(_TABLE, _COLUMN)

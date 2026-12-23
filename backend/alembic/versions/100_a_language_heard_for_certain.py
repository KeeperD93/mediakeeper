"""A play recorded by an older version says whether its language was heard for certain

Those versions noted the language of the first track of the file, heard or not. When the file
holds no other language there is no doubt, and the trophies on languages keep such a play: the
library pass asks the media server once about each title, and writes the answer here
(``playback_sessions.language_certain``). Nullable with no backfill: empty until then.

Revision ID: 100_a_language_heard_for_certain
Revises: 099_a_sign_in_can_be_closed_for_good
Create Date: 2026-12-23
"""
import sqlalchemy as sa
from alembic import op

revision = "100_a_language_heard_for_certain"
down_revision = "099_a_sign_in_can_be_closed_for_good"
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

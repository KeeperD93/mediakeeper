"""Which titles an XP boost event covers

``xp_boost_events.title_criteria`` holds the title criteria of a bonus, as
``{"libraries": ["<Emby library id>", ...]}``. Empty on every existing event, so
they keep covering every title: a bonus limited to libraries is a new setting,
never a change to the ones already running. Libraries are held by their Emby id,
which an admin's choice survives, while a watched title is matched to one through
the library name kept on it. The column is a JSON map rather than one column per
criterion: the criteria still to come
(genres, release years, original language, all-or-any) then ship without another
migration. Downgrade drops the column.

Revision ID: 075_xp_boost_title_criteria
Revises: 074_help_xp_levels_rewrite
Create Date: 2026-12-14
"""
import sqlalchemy as sa
from alembic import op

revision = "075_xp_boost_title_criteria"
down_revision = "074_help_xp_levels_rewrite"
branch_labels = None
depends_on = None

_TABLE = "xp_boost_events"
_COLUMN = "title_criteria"


def _columns() -> set[str]:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(_TABLE)}


def upgrade() -> None:
    if _COLUMN not in _columns():
        op.add_column(_TABLE, sa.Column(_COLUMN, sa.JSON(), nullable=True))


def downgrade() -> None:
    if _COLUMN in _columns():
        op.drop_column(_TABLE, _COLUMN)

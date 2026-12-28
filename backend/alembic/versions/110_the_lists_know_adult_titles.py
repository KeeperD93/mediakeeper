"""The lists know which of their titles are adult

``adult_signals`` keeps what TMDB said of each title some list holds, for the lists to hide the adult ones from the
members who hide them everywhere else. One row per title, about nobody.

Nothing to fill in: once started, the server asks TMDB about these titles, a few minutes every hour.

Revision ID: 110_the_lists_know_adult_titles
Revises: 109_a_recalculation_can_be_undone
Create Date: 2026-12-28
"""
import sqlalchemy as sa
from alembic import op

revision = "110_the_lists_know_adult_titles"
down_revision = "109_a_recalculation_can_be_undone"
branch_labels = None
depends_on = None

_TABLE = "adult_signals"


def _is_there() -> bool:
    return sa.inspect(op.get_bind()).has_table(_TABLE)


def upgrade() -> None:
    # The test database is built from the models, which already hold it.
    if not _is_there():
        op.create_table(
            _TABLE,
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("tmdb_id", sa.Integer(), nullable=False),
            sa.Column("media_type", sa.String(20), nullable=False),
            sa.Column("is_adult", sa.Boolean(), nullable=False),
            sa.Column("genreless", sa.Boolean(), nullable=False),
            sa.Column("asked_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("asked_in", sa.String(20), nullable=False),
            sa.UniqueConstraint("tmdb_id", "media_type", name="uq_adult_signals_media"),
        )


def downgrade() -> None:
    if _is_there():
        op.drop_table(_TABLE)

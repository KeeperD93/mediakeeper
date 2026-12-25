"""A finished series stays finished

The trophies of whole series and whole seasons read what the libraries hold today: a series
removed once watched counted no more. ``finished_series`` keeps, for each member, those that
were counted, by the plays that prove them. They leave with the account.

No backfill: the first check of each member keeps what the libraries still hold.

Revision ID: 106_a_finished_series_stays_finished
Revises: 102_help_a_visit_is_what_counts
Create Date: 2026-12-25
"""
import sqlalchemy as sa
from alembic import op

revision = "106_a_finished_series_stays_finished"
down_revision = "102_help_a_visit_is_what_counts"
branch_labels = None
depends_on = None

_FINISHED = "finished_series"


def _has_table(table: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(table)


def upgrade() -> None:
    # The test database is built from the models, which already hold all of it.
    if not _has_table(_FINISHED):
        op.create_table(
            _FINISHED,
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("series_key", sa.String(length=500), nullable=False),
            sa.Column("season_number", sa.Integer(), nullable=False),
            sa.Column("series_name", sa.String(length=500), nullable=False),
            sa.Column("plays", sa.JSON(), nullable=False),
            sa.Column("kept_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("user_id", "series_key", "season_number", name="uq_finished_series_member"),
        )


def downgrade() -> None:
    if _has_table(_FINISHED):
        op.drop_table(_FINISHED)

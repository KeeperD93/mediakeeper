"""A finished series stays finished

The trophies of whole series and whole seasons read what the libraries hold today: a series
removed once watched counted no more. ``finished_series`` keeps, for each member, those that
were counted, by the plays that prove them. They leave with the account.

``series_outlines`` holds the episodes TMDB lists of a series that was watched and that no library
holds any more, and those the libraries held of it: they say whether one removed before it was counted
was finished.

``library_titles`` learns which titles are in 4K: the hundred percent does not ask for what the
libraries hold nothing of.

No backfill: the first check of each member keeps what the libraries still hold, and TMDB is asked
by the scans that follow. The hourly pass over the libraries fills in the new column.

Revision ID: 106_a_finished_series_stays_finished
Revises: 105_a_member_follows_a_series
Create Date: 2026-12-25
"""
import sqlalchemy as sa
from alembic import op

revision = "106_a_finished_series_stays_finished"
down_revision = "105_a_member_follows_a_series"
branch_labels = None
depends_on = None

_FINISHED, _OUTLINES = "finished_series", "series_outlines"


def _has_table(table: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(table)


def _has_4k() -> bool:
    return "is_4k" in {column["name"] for column in sa.inspect(op.get_bind()).get_columns("library_titles")}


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
    if not _has_table(_OUTLINES):
        op.create_table(
            _OUTLINES,
            sa.Column("tmdb_id", sa.Integer(), primary_key=True, autoincrement=False),
            sa.Column("seasons", sa.JSON(), nullable=True),
            sa.Column("held", sa.JSON(), nullable=True),
            sa.Column("asked_at", sa.DateTime(timezone=True), nullable=True),
        )
    if not _has_4k():
        op.add_column("library_titles", sa.Column("is_4k", sa.Boolean(), nullable=True))


def downgrade() -> None:
    if _has_4k():
        op.drop_column("library_titles", "is_4k")
    for table in (_OUTLINES, _FINISHED):
        if _has_table(table):
            op.drop_table(table)

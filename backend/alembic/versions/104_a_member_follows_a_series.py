"""A member follows a series, and waits for a film

``series_follows`` holds which member follows which series. ``followed_series`` holds, once per
series, the episodes nobody needs to hear about any more: hundreds of followers are told from one
comparison, and an episode replaced by a better copy is not told twice.

``release_reminders`` was there already, with no screen to fill it. It now keeps what the calendar
shows, the title and its poster, whether it is adult, for whoever hides these later on, and the day
TMDB was last asked for the date, which can move.

Additions only: a reminder made before this keeps what it holds.

Revision ID: 104_a_member_follows_a_series
Revises: 103_a_trophy_waits_for_its_window
Create Date: 2026-12-25
"""
import sqlalchemy as sa
from alembic import op

revision = "104_a_member_follows_a_series"
down_revision = "103_a_trophy_waits_for_its_window"
branch_labels = None
depends_on = None

_FOLLOWS = "series_follows"
_SERIES = "followed_series"
_REMINDERS = "release_reminders"


def _new_columns() -> list[sa.Column]:
    # Fresh Column objects on every call: a Column can only belong to one table.
    return [
        sa.Column("title", sa.String(length=500), nullable=True),
        sa.Column("poster_url", sa.String(length=500), nullable=True),
        sa.Column("is_adult", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("checked_on", sa.Date(), nullable=True),
    ]


def _has(table: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(table)


def _reminder_columns() -> set[str]:
    return {column["name"] for column in sa.inspect(op.get_bind()).get_columns(_REMINDERS)}


def upgrade() -> None:
    # The test database is built from the models, which already hold all of it.
    known = _reminder_columns()
    for column in _new_columns():
        if column.name not in known:
            op.add_column(_REMINDERS, column)
    if not _has(_FOLLOWS):
        op.create_table(
            _FOLLOWS,
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("tmdb_id", sa.Integer(), nullable=False),
            sa.Column("title", sa.String(length=500), nullable=False),
            sa.Column("poster_url", sa.String(length=500), nullable=True),
            sa.Column("is_adult", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("user_id", "tmdb_id", name="uq_series_follow"),
        )
        op.create_index("ix_series_follows_tmdb_id", _FOLLOWS, ["tmdb_id"])
    if not _has(_SERIES):
        op.create_table(
            _SERIES,
            sa.Column("tmdb_id", sa.Integer(), primary_key=True, autoincrement=False),
            sa.Column("known_episodes", sa.JSON(), nullable=True),
        )


def downgrade() -> None:
    for table in (_SERIES, _FOLLOWS):
        if _has(table):
            op.drop_table(table)
    known = _reminder_columns()
    for column in _new_columns():
        if column.name in known:
            op.drop_column(_REMINDERS, column.name)

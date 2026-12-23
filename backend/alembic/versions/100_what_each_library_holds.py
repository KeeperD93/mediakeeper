"""What each library holds, title by title

Only how many films and episodes a library holds was known. Whether somebody watched all of it, or
all of a series, asks for the titles themselves: ``library_titles`` lists them, and the hourly pass
over the libraries keeps it, from the answers it already gets.

A library is judged once its titles have been read completely for seven days, as the media server
can take days to read a new one. ``complete_readings`` counts those readings from 0. It is left
empty on the libraries already here: that is what tells the first reading that they are no
newcomers, and that the counts of before can prove nothing is missing. ``quiet_readings`` counts
the last ones that brought no title: a library that still fills up cannot be judged either.

No backfill: only the media server knows the titles, and a migration cannot depend on it.

Revision ID: 100_what_each_library_holds
Revises: 099_a_sign_in_can_be_closed_for_good
Create Date: 2026-12-23
"""
import sqlalchemy as sa
from alembic import op

revision = "100_what_each_library_holds"
down_revision = "099_a_sign_in_can_be_closed_for_good"
branch_labels = None
depends_on = None

_TITLES = "library_titles"
_CACHE = "library_cache"


def _new_columns() -> list[sa.Column]:
    # Fresh Column objects on every call: a Column can only belong to one table.
    return [
        sa.Column("listed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("complete_readings", sa.Integer(), nullable=True),
        sa.Column("quiet_readings", sa.Integer(), nullable=False, server_default="0"),
    ]


def _columns(table: str) -> set[str]:
    return {column["name"] for column in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade() -> None:
    # The test database is built from the models, which already hold all of it.
    known = _columns(_CACHE)
    for column in _new_columns():
        if column.name not in known:
            op.add_column(_CACHE, column)
    if sa.inspect(op.get_bind()).has_table(_TITLES):
        return
    op.create_table(
        _TITLES,
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("library_id", sa.String(length=100), nullable=False),
        sa.Column("item_id", sa.String(length=100), nullable=True),
        sa.Column("item_type", sa.String(length=20), nullable=False),
        sa.Column("name", sa.String(length=500), nullable=False),
        sa.Column("series_id", sa.String(length=100), nullable=True),
        sa.Column("series_key", sa.String(length=500), nullable=True),
        sa.Column("season_number", sa.Integer(), nullable=True),
        sa.Column("episode_number", sa.Integer(), nullable=True),
        sa.Column("last_episode_number", sa.Integer(), nullable=True),
        sa.Column("runtime_ticks", sa.BigInteger(), nullable=True),
        sa.Column("tmdb_id", sa.Integer(), nullable=True),
        sa.Column("released_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("arrived_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("missed_readings", sa.Integer(), nullable=False),
        sa.UniqueConstraint("library_id", "item_id", name="uq_library_titles_library_item"),
    )
    for column in ("series_id", "series_key", "tmdb_id"):
        op.create_index(f"ix_library_titles_{column}", _TITLES, [column])


def downgrade() -> None:
    if sa.inspect(op.get_bind()).has_table(_TITLES):
        op.drop_table(_TITLES)
    known = _columns(_CACHE)
    for column in _new_columns():
        if column.name in known:
            op.drop_column(_CACHE, column.name)

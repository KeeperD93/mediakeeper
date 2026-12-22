"""What a watched title is, remembered: its series, its length, its collection

An episode only kept the name of its series, which a rename moves and two series
can share: nothing could tell for sure which episodes belong together. The plays
and the titles counted as watched now keep the id the media server gives.

A history imported from another statistics tool knows how long somebody watched
and not how long the title lasts, so nothing tells whether it was watched to the
end. ``runtime_ticks`` holds that length, read from the media server. It stays
apart from ``duration_ticks``, whose 0 is how every screen tells an imported play.

The index of the library learns the TMDB collection a film is part of, and when
TMDB answered: a film of no collection is not one still to ask about. A series has
no collection, so one whose language is known has nothing left to ask.

A title that leaves the library leaves the index too, and everything the trophies
read of it was lost. ``removed_titles`` keeps it for the titles somebody watched,
apart from the index: whoever asks that one what is available goes on not finding
them. Those removed before this are gone for good.

Nullable with no backfill beyond that: only the media server and TMDB know, and a
migration cannot depend on them. The periodic passes fill in what is already here.

Revision ID: 092_a_watched_title_is_remembered
Revises: 090_a_title_can_be_marked_adult_by_hand
Create Date: 2026-12-22
"""
import sqlalchemy as sa
from alembic import op

revision = "092_a_watched_title_is_remembered"
down_revision = "090_a_title_can_be_marked_adult_by_hand"
branch_labels = None
depends_on = None

_REMOVED = "removed_titles"


def _new_columns() -> list[tuple[str, sa.Column]]:
    # Fresh Column objects on every call: a Column can only belong to one table.
    return [
        ("playback_sessions", sa.Column("series_id", sa.String(length=100), nullable=True)),
        ("playback_sessions", sa.Column("runtime_ticks", sa.BigInteger(), nullable=True)),
        ("playback_completions", sa.Column("series_id", sa.String(length=100), nullable=True)),
        ("emby_tmdb_index", sa.Column("collection_id", sa.Integer(), nullable=True)),
        ("emby_tmdb_index", sa.Column("enriched_at", sa.DateTime(timezone=True), nullable=True)),
    ]


def _has_column(table: str, column: str) -> bool:
    return column in {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade() -> None:
    # The test database is built from the models, which already hold all of it.
    for table, column in _new_columns():
        if not _has_column(table, column.name):
            op.add_column(table, column)
    op.execute(
        "UPDATE emby_tmdb_index SET enriched_at = CURRENT_TIMESTAMP "
        "WHERE media_type = 'tv' AND original_language IS NOT NULL"
    )
    if not sa.inspect(op.get_bind()).has_table(_REMOVED):
        op.create_table(
            _REMOVED,
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("emby_item_id", sa.String(length=64), nullable=False),
            sa.Column("tmdb_id", sa.Integer(), nullable=False),
            sa.Column("media_type", sa.String(length=20), nullable=False),
            sa.Column("title", sa.String(length=500), nullable=True),
            sa.Column("production_year", sa.SmallInteger(), nullable=True),
            sa.Column("original_language", sa.String(length=2), nullable=True),
            sa.Column("collection_id", sa.Integer(), nullable=True),
            sa.Column("enriched_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("date_created", sa.DateTime(timezone=True), nullable=True),
            sa.Column("removed_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_removed_titles_emby_item_id", _REMOVED, ["emby_item_id"], unique=True)


def downgrade() -> None:
    if sa.inspect(op.get_bind()).has_table(_REMOVED):
        op.drop_table(_REMOVED)
    for table, column in _new_columns():
        if _has_column(table, column.name):
            op.drop_column(table, column.name)

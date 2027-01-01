"""A title knows its genres by their number, and whether it is a Christmas film

Five trophies ask for a movie of one genre. The plays only hold the names the media server gives,
in the language it was set to: in German or in Japanese none of them was the expected one. TMDB
numbers its genres, the same in every language: ``emby_tmdb_index.genre_ids`` keeps these, and
``removed_titles.genre_ids`` for a title that left the library. Next to it, ``christmas`` says whether
TMDB files the film under Christmas: a sixth trophy only had the words of the title to go by.

Nullable with no backfill: only TMDB knows, and a migration cannot depend on it. Empty until the
library scan has asked it, the titles somebody watched first; those it answered about before are
asked about once more, and keep meanwhile what is known of them.

Revision ID: 104_a_title_knows_its_genres
Revises: 103_a_trophy_waits_for_its_window
Create Date: 2026-12-25
"""
import sqlalchemy as sa
from alembic import op

revision = "104_a_title_knows_its_genres"
down_revision = "103_a_trophy_waits_for_its_window"
branch_labels = None
depends_on = None

_TABLES = ("emby_tmdb_index", "removed_titles")
_COLUMNS = (("genre_ids", sa.JSON()), ("christmas", sa.Boolean()))


def _has(table: str) -> set[str]:
    return {column["name"] for column in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade() -> None:
    # The test database is built from the models, which already hold the columns.
    for table in _TABLES:
        there = _has(table)
        for name, kind in _COLUMNS:
            if name not in there:
                op.add_column(table, sa.Column(name, kind, nullable=True))


def downgrade() -> None:
    for table in _TABLES:
        there = _has(table)
        for name, _ in _COLUMNS:
            if name in there:
                op.drop_column(table, name)

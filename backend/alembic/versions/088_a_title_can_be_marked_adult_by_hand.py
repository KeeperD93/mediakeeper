"""A title can be marked as adult by hand

The automatic nets let a few pornographic titles through, because their TMDB
page says nothing about them. A member can now report one, and an admin decides
whether it is hidden. This table holds one row per title with that decision.

Unique on the TMDB id and the media type together: a film and a series can
carry the same id, and marking one must never hide the other. A rejected row is
kept, or the same title could be reported again. The links to the two accounts
empty when an account leaves (SET NULL): the decision stays in force.

Revision ID: 088_a_title_can_be_marked_adult_by_hand
Revises: 086_an_event_remembers_the_start_it_announced
Create Date: 2026-12-22
"""
import sqlalchemy as sa
from alembic import op

revision = "088_a_title_can_be_marked_adult_by_hand"
down_revision = "086_an_event_remembers_the_start_it_announced"
branch_labels = None
depends_on = None

TABLE = "adult_marks"
STATUS_INDEX = "ix_adult_marks_status"
REPORTER_INDEX = "ix_adult_marks_reporter_user_id"


def upgrade() -> None:
    op.create_table(
        TABLE,
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tmdb_id", sa.Integer(), nullable=False),
        sa.Column("media_type", sa.String(20), nullable=False),
        sa.Column("title", sa.String(500), nullable=False),
        sa.Column("year", sa.Integer(), nullable=True),
        sa.Column("poster_url", sa.String(500), nullable=True),
        sa.Column("status", sa.String(20), server_default="pending", nullable=False),
        sa.Column(
            "reporter_user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "reviewer_user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("tmdb_id", "media_type", name="uq_adult_marks_media"),
    )
    op.create_index(STATUS_INDEX, TABLE, ["status"])
    op.create_index(REPORTER_INDEX, TABLE, ["reporter_user_id"])


def downgrade() -> None:
    op.drop_index(REPORTER_INDEX, table_name=TABLE)
    op.drop_index(STATUS_INDEX, table_name=TABLE)
    op.drop_table(TABLE)

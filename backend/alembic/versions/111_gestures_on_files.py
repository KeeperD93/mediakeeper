"""Gestures on files

``file_gestures`` and ``file_gesture_lines`` keep what is done to the files of the media from the file manager: who,
when, and for each file from where to where. An administrator can take a gesture back from there.

Nothing to fill in: only the file manager writes there.

Revision ID: 111_gestures_on_files
Revises: 110_the_lists_know_adult_titles
Create Date: 2027-01-02
"""
import sqlalchemy as sa
from alembic import op

revision = "111_gestures_on_files"
down_revision = "110_the_lists_know_adult_titles"
branch_labels = None
depends_on = None

_GESTURES, _LINES = "file_gestures", "file_gesture_lines"


def _is_there(table: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(table)


def upgrade() -> None:
    # The test database is built from the models, which already hold them.
    if not _is_there(_GESTURES):
        op.create_table(
            _GESTURES,
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("origin", sa.String(16), nullable=False),
            sa.Column("kind", sa.String(16), nullable=False),
            sa.Column("status", sa.String(16), nullable=False),
            sa.Column("asked_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("undoes", sa.String(36), sa.ForeignKey(f"{_GESTURES}.id", ondelete="SET NULL"), nullable=True),
            sa.Column("total", sa.Integer(), nullable=False),
            sa.Column("done", sa.Integer(), nullable=False),
            sa.Column("expected_files", sa.Integer(), nullable=True),
        )
        for column in ("user_id", "status", "asked_at"):
            op.create_index(f"ix_{_GESTURES}_{column}", _GESTURES, [column])
    if not _is_there(_LINES):
        op.create_table(
            _LINES,
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("gesture_id", sa.String(36), sa.ForeignKey(f"{_GESTURES}.id", ondelete="CASCADE"), nullable=False),
            sa.Column("rank", sa.Integer(), nullable=False),
            sa.Column("line", sa.JSON(), nullable=False),
            sa.Column("result", sa.String(40), nullable=True),
            sa.Column("undone_at", sa.DateTime(timezone=True), nullable=True),
        )
        op.create_index("uq_file_gesture_lines_rank", _LINES, ["gesture_id", "rank"], unique=True)


def downgrade() -> None:
    for table in (_LINES, _GESTURES):
        if _is_there(table):
            op.drop_table(table)

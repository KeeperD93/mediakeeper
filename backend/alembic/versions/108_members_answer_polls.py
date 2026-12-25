"""Members answer polls

``polls`` holds the questions the administrators ask, and the answers to the anonymous ones, all in
one value: a row each would give their authors away. ``poll_answers`` says who answered, so that a
member counts once and is paid once, with their answer when the poll is not anonymous, and whether
their XP waits for the end of the poll.

Additions only. A downgrade drops the polls with their answers; the XP they paid stays.

Revision ID: 108_members_answer_polls
Revises: 107_the_past_waits_to_be_recalculated
Create Date: 2026-12-25
"""
import sqlalchemy as sa
from alembic import op

revision = "108_members_answer_polls"
down_revision = "107_the_past_waits_to_be_recalculated"
branch_labels = None
depends_on = None

_POLLS, _ANSWERS = "polls", "poll_answers"


def _has(table: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(table)


def upgrade() -> None:
    # The test database is built from the models, which already hold both.
    if not _has(_POLLS):
        op.create_table(
            _POLLS,
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("author_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("question", sa.String(length=200), nullable=False),
            sa.Column("description", sa.String(length=1000), nullable=True),
            sa.Column("options", sa.JSON(), nullable=False),
            sa.Column("free_text", sa.Boolean(), nullable=False),
            sa.Column("multiple", sa.Boolean(), nullable=False),
            sa.Column("anonymous", sa.Boolean(), nullable=False),
            sa.Column("results_visible", sa.Boolean(), nullable=False),
            sa.Column("names_visible", sa.Boolean(), nullable=False),
            sa.Column("audience", sa.String(length=12), nullable=False),
            sa.Column("revision", sa.Integer(), nullable=False),
            sa.Column("ballots", sa.JSON(), nullable=False),
            sa.Column("result_days", sa.Integer(), nullable=True),
            sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("announced_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("reminded_on", sa.Date(), nullable=True),
            sa.Column("result_announced_at", sa.DateTime(timezone=True), nullable=True),
            sa.CheckConstraint("NOT (anonymous AND names_visible)", name="ck_poll_anonymous_hides_names"),
            sa.CheckConstraint(
                "audience IN ('everyone', 'staff', 'admins', 'moderators')", name="ck_poll_audience",
            ),
        )
        op.create_index("ix_polls_author_id", _POLLS, ["author_id"])
        op.create_index("ix_polls_ends_at", _POLLS, ["ends_at"])
    if not _has(_ANSWERS):
        op.create_table(
            _ANSWERS,
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("poll_id", sa.Integer(), sa.ForeignKey("polls.id", ondelete="CASCADE"), nullable=False),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("value", sa.JSON(), nullable=True),
            sa.Column("proof", sa.String(length=64), nullable=True),
            sa.Column("xp_due", sa.Boolean(), nullable=False),
            sa.UniqueConstraint("poll_id", "user_id", name="uq_poll_answer_member"),
            sa.CheckConstraint("value IS NULL OR proof IS NULL", name="ck_poll_answer_never_both"),
        )
        op.create_index("ix_poll_answers_user_id", _ANSWERS, ["user_id"])


def downgrade() -> None:
    for table in (_ANSWERS, _POLLS):
        if _has(table):
            op.drop_table(table)

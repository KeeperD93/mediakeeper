"""A member picks when their phone is told, and what comes in a burst leaves as one

Two settings join the choices of an account: quiet hours, when no phone is told of
anything that can wait, and one summary a day in place of the rest. Both start off, with
their usual hours ready: 23:00 to 07:00, and 09:00. Two more columns say from which day
a summary may go out, and when the last one was settled.

``push_windows`` holds, for each member and each situation, until when the next messages
wait to leave together, and which lines of the bell are waiting. In the database and not
in memory: the web server and the background worker both send, and a restart in the
middle of a window would lose them.

Additions only. The table leaves with its account (CASCADE), being strictly personal.

Revision ID: 094_a_member_picks_when_they_are_told
Revises: 092_names_in_other_alphabets_stay_apart
Create Date: 2026-12-22
"""
import sqlalchemy as sa
from alembic import op

revision = "094_a_member_picks_when_they_are_told"
down_revision = "092_names_in_other_alphabets_stay_apart"
branch_labels = None
depends_on = None

SETTINGS = "user_notification_settings"
WINDOWS = "push_windows"


def upgrade() -> None:
    for column in (
        sa.Column("quiet_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("quiet_from", sa.Time(), nullable=False, server_default="23:00:00"),
        sa.Column("quiet_until", sa.Time(), nullable=False, server_default="07:00:00"),
        sa.Column("summary_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("summary_at", sa.Time(), nullable=False, server_default="09:00:00"),
        sa.Column("summary_from", sa.Date(), nullable=True),
        sa.Column("summary_settled_at", sa.DateTime(timezone=True), nullable=True),
    ):
        op.add_column(SETTINGS, column)
    op.create_table(
        WINDOWS,
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("kind", sa.String(50), nullable=False),
        sa.Column("closes_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("waiting", sa.JSON(), nullable=True),
        # Also what a window is looked up by.
        sa.UniqueConstraint("user_id", "kind", name="uq_push_windows_user_kind"),
    )


def downgrade() -> None:
    op.drop_table(WINDOWS)
    for name in (
        "summary_settled_at", "summary_from", "summary_at", "summary_enabled",
        "quiet_until", "quiet_from", "quiet_enabled",
    ):
        op.drop_column(SETTINGS, name)

"""A name reset before the update stays refused after it

A name still owed reads two ways: with a date, an administrator took it back and its owner
cannot keep it; without one, it was given at the creation and staff may keep it in one click.
The reset itself writes that date now. In the published versions it did not, so a name that
its owner had never picked, reset there, would be offered again.

The admin journal remembers each reset. Those versions date every pick, so an administrator's
undated name with a reset in the journal was not picked since: it takes the date of the last
one. A member's stays undated: 072 stored a provisional pseudo for them, refused either way.

Revision ID: 098_a_name_reset_before_the_update_stays_refused
Revises: 097_a_right_password_spares_the_address
Create Date: 2026-12-23
"""
import sqlalchemy as sa
from alembic import op

revision = "098_a_name_reset_before_the_update_stays_refused"
down_revision = "097_a_right_password_spares_the_address"
branch_labels = None
depends_on = None

_PROFILES = sa.table(
    "user_profiles",
    sa.column("user_id", sa.Integer),
    sa.column("role", sa.String),
    sa.column("display_name_must_set", sa.Boolean),
    sa.column("display_name_changed_at", sa.DateTime(timezone=True)),
)
_JOURNAL = sa.table(
    "admin_audit_log",
    sa.column("target_user_id", sa.Integer),
    sa.column("action", sa.String),
    sa.column("created_at", sa.DateTime(timezone=True)),
)
_CHANGED_AT = _PROFILES.c.display_name_changed_at
_LAST_RESET = (
    sa.select(sa.func.max(_JOURNAL.c.created_at))
    .where(
        _JOURNAL.c.target_user_id == _PROFILES.c.user_id,
        _JOURNAL.c.action == "user.display_name_reset",
    )
    .scalar_subquery()
)


def _date_the_owed_names(when: sa.ColumnElement[bool], date: sa.ColumnElement | None) -> None:
    op.execute(
        _PROFILES.update()
        .where(_PROFILES.c.display_name_must_set, when)
        .values(display_name_changed_at=date)
    )


def upgrade() -> None:
    _date_the_owed_names(sa.and_(_PROFILES.c.role == "admin", _CHANGED_AT.is_(None)), _LAST_RESET)


def downgrade() -> None:
    """Take back the dates the upgrade gave: those copied from the journal."""
    _date_the_owed_names(_CHANGED_AT == _LAST_RESET, None)

"""A right password under an administrator's name never counts against the address

A member may bear an administrator's name on the media server. Their password there is right
and still counts against that name, or somebody could try any number of them by changing
theirs. It must not count against the address, where nobody guessed wrong: the next typo of
anyone would lock the whole household out.

``security_attempts.on_address`` says which failures the address counter reads. Those already
stored all count, as they did: they leave the window within minutes. The constant default
spares PostgreSQL from writing the table again.

Revision ID: 097_a_right_password_spares_the_address
Revises: 096_a_watched_title_is_remembered
Create Date: 2026-12-22
"""
import sqlalchemy as sa
from alembic import op

revision = "097_a_right_password_spares_the_address"
down_revision = "096_a_watched_title_is_remembered"
branch_labels = None
depends_on = None

TABLE = "security_attempts"
COLUMN = "on_address"
CHECK = "ck_security_attempts_on_address_bool"


def _has_column() -> bool:
    return COLUMN in {column["name"] for column in sa.inspect(op.get_bind()).get_columns(TABLE)}


def upgrade() -> None:
    if _has_column():
        return
    op.add_column(TABLE, sa.Column(COLUMN, sa.Integer(), nullable=False, server_default="1"))
    # SQLite cannot add a check to a table: its test databases take it from the model.
    if op.get_bind().dialect.name == "postgresql":
        op.create_check_constraint(CHECK, TABLE, f"{COLUMN} IN (0, 1)")


def downgrade() -> None:
    # Its check goes with it.
    op.drop_column(TABLE, COLUMN)

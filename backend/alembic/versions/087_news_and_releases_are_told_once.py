"""A news item and a portal version are each told to the members once

The bell now says when a news item comes out and when the portal runs a new
version. Both are spotted by a check that runs on a timer, so each needs a mark
or it would be told again at every pass.

A news item gets a column holding when it was announced, empty until then. It
says nothing of the dates of the item: moving or editing one that is already
out does not make it news again. The items already out when this ships are
marked, or the first pass would pour them all into every bell; one planned for
later is left empty, its turn still to come.

The version last announced is a setting. An instance that already has accounts
is given the release before the one this migration ships in, so that its members
hear about the version bringing it. A new instance is given nothing, which is
how it is recognised. One that already holds the setting keeps it: it says how
far the members were told, and going back through here does not change that. For
the same reason the downgrade leaves it behind, where nothing reads it.

Revision ID: 087_news_and_releases_are_told_once
Revises: 086_an_event_remembers_the_start_it_announced
Create Date: 2026-12-22
"""
import sqlalchemy as sa
from alembic import op

revision = "087_news_and_releases_are_told_once"
down_revision = "086_an_event_remembers_the_start_it_announced"
branch_labels = None
depends_on = None

TABLE = "news"
COLUMN = "announced_at"
VERSION_KEY = "portal.announced_version"
PREVIOUS_RELEASE = "1.0.0-rc.10"

_news = sa.table(
    TABLE,
    sa.column("start_at", sa.DateTime(timezone=True)),
    sa.column(COLUMN, sa.DateTime(timezone=True)),
)
_settings = sa.table(
    "settings",
    sa.column("key", sa.String),
    sa.column("value", sa.Text),
    sa.column("updated_at", sa.DateTime(timezone=True)),
)
_users = sa.table("users", sa.column("id", sa.Integer))


def upgrade() -> None:
    op.add_column(TABLE, sa.Column(COLUMN, sa.DateTime(timezone=True), nullable=True))
    op.execute(
        _news.update()
        .where(sa.or_(_news.c.start_at.is_(None), _news.c.start_at <= sa.func.now()))
        .values({COLUMN: sa.func.now()})
    )
    op.execute(
        _settings.insert().from_select(
            ["key", "value", "updated_at"],
            sa.select(
                sa.literal(VERSION_KEY, literal_execute=True),
                sa.literal(PREVIOUS_RELEASE, literal_execute=True),
                sa.func.now(),
            ).where(
                sa.exists(sa.select(_users.c.id)),
                ~sa.exists(sa.select(_settings.c.key).where(_settings.c.key == VERSION_KEY)),
            ),
        )
    )


def downgrade() -> None:
    op.drop_column(TABLE, COLUMN)

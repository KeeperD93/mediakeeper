"""The past waits to be recalculated

``runtime_minutes``, in ``emby_tmdb_index`` and ``removed_titles``: how long a film lasts, as TMDB says it.
An imported play only says how long it went on, and once the film left the library TMDB alone tells whether
that was to the end. Kept with the title, for a history imported later as well. Empty until the library scan
has asked: only TMDB knows, and a migration cannot depend on it.

Two settings the full recalculation of trophies and XP starts from:

- ``portal.recalc_awaited_since``: when an installation that has plays was updated. A new one has no past.
- ``portal.xp_history_start``: the first moment the XP ledger kept. What was watched before it had been
  paid already. Looked up in the ledger each time, it would move back with the first trophy given the day
  it was really earned, and all that came in between would be paid twice.

A setting already there is never replaced. ``downgrade`` leaves both: the version before ignores them, and the
day of the update is not the one somebody comes back to it.

Revision ID: 107_the_past_waits_to_be_recalculated
Revises: 106_a_finished_series_stays_finished
Create Date: 2026-12-25
"""
from datetime import UTC, datetime, timedelta

import sqlalchemy as sa
from alembic import context, op

revision = "107_the_past_waits_to_be_recalculated"
down_revision = "106_a_finished_series_stays_finished"
branch_labels = None
depends_on = None

_TABLES, _LENGTH = ("emby_tmdb_index", "removed_titles"), "runtime_minutes"
_AWAITED, _HISTORY_START = "portal.recalc_awaited_since", "portal.xp_history_start"
_WHEN = sa.DateTime(timezone=True)
_SETTINGS = sa.table(
    "settings", sa.column("key", sa.String), sa.column("value", sa.Text), sa.column("updated_at", _WHEN),
)
_PLAYS = sa.table("playback_sessions", sa.column("id", sa.Integer))
_LEDGER = sa.table(
    "xp_ledger", sa.column("action", sa.String), sa.column("reference", sa.String), sa.column("created_at", _WHEN),
)
# A watched title of the rule of today, dated by its title. The former one paid when the playback closed, after it.
_BY_ITS_TITLE = sa.and_(_LEDGER.c.action.in_(("watch_movie", "watch_episode")), _LEDGER.c.reference.like("%:c%"))
_AFTER_ITS_TITLE = timedelta(hours=1)


def _has_length(table: str) -> bool:
    return _LENGTH in {column["name"] for column in sa.inspect(op.get_bind()).get_columns(table)}


def _first(which: sa.ColumnElement[bool]) -> datetime | None:
    moment = op.get_bind().scalar(
        sa.select(sa.func.min(_LEDGER.c.created_at)).where(_LEDGER.c.action != "achievement_unlocked", which)
    )
    # SQLite drops the offset.
    return moment.replace(tzinfo=UTC) if moment and moment.tzinfo is None else moment


def _set_once(key: str, moment: datetime) -> None:
    if op.get_bind().scalar(sa.select(_SETTINGS.c.key).where(_SETTINGS.c.key == key)) is None:
        op.execute(_SETTINGS.insert().values(
            key=key, value=moment.astimezone(UTC).isoformat(), updated_at=datetime.now(UTC),
        ))


def upgrade() -> None:
    for table in _TABLES:
        # The test database is built from the models, which already hold the column.
        if not _has_length(table):
            op.add_column(table, sa.Column(_LENGTH, sa.Integer(), nullable=True))
    if context.is_offline_mode():
        op.execute("-- Offline SQL mode: what the installation already holds is only read online.")
        return
    if op.get_bind().scalar(sa.select(_PLAYS.c.id).limit(1)) is not None:
        _set_once(_AWAITED, datetime.now(UTC))
    closed, titled = _first(sa.not_(_BY_ITS_TITLE)), _first(_BY_ITS_TITLE)
    if starts := [moment for moment in (closed and closed - _AFTER_ITS_TITLE, titled) if moment]:
        _set_once(_HISTORY_START, min(starts))


def downgrade() -> None:
    for table in _TABLES:
        if _has_length(table):
            op.drop_column(table, _LENGTH)

"""One row for each, and no index another one replaces

An alert read, a message reported or a title put forward, sent twice at once, left two rows: each now
has an index that lets one in. Of those already there twice:
- an alert read keeps its first row, the others say the same;
- a report keeps every row: one still waits, with its reason if any has one, the others are handled;
- a title put forward keeps the row the banner shows first;
- the lounge of the chat, made by two first visits at once, keeps its oldest room with the messages of both.

The plays in progress, asked for every five seconds, have an index of their own, of a few rows.

An index whose columns begin another one is kept up to date for nothing: 65 go, each only where the
other is there. Going back creates them again; the rows do not come back.

Revision ID: 113_one_row_for_each
Revises: 112_members_react_to_the_news
Create Date: 2027-01-02
"""
import sqlalchemy as sa
from alembic import context, op

revision = "113_one_row_for_each"
down_revision = "112_members_react_to_the_news"
branch_labels = None
depends_on = None

_READ_TWICE = "DELETE FROM seen_alerts WHERE id NOT IN (SELECT min(id) FROM seen_alerts GROUP BY user_id, alert_id)"
_REPORTED_TWICE = """
UPDATE chat_reports SET handled = true WHERE id IN (
    SELECT id FROM (
        SELECT id, row_number() OVER (
            PARTITION BY message_id, reporter_id ORDER BY CASE WHEN reason IS NULL OR reason = '' THEN 1 ELSE 0 END, id
        ) AS place
        FROM chat_reports WHERE handled IS false AND reporter_id IS NOT NULL
    ) AS ranked WHERE place > 1
)"""
_FEATURED_TWICE = """
DELETE FROM featured_heroes WHERE id IN (
    SELECT id FROM (
        SELECT id, row_number() OVER (
            PARTITION BY tmdb_id, media_type ORDER BY CASE WHEN active THEN 0 ELSE 1 END, sort_order, id DESC
        ) AS place
        FROM featured_heroes
    ) AS ranked WHERE place > 1
)"""

# With a single lounge, neither of the two writes anything.
_SAID_IN_ANOTHER_LOUNGE = """
UPDATE chat_messages SET room_id = (SELECT min(id) FROM chat_rooms WHERE type = 'lounge' AND name = 'lounge')
WHERE room_id IN (
    SELECT id FROM (
        SELECT id, row_number() OVER (ORDER BY id) AS place
        FROM chat_rooms WHERE type = 'lounge' AND name = 'lounge'
    ) AS ranked WHERE place > 1
)"""
_OTHER_LOUNGES = """
DELETE FROM chat_rooms WHERE id IN (
    SELECT id FROM (
        SELECT id, row_number() OVER (ORDER BY id) AS place
        FROM chat_rooms WHERE type = 'lounge' AND name = 'lounge'
    ) AS ranked WHERE place > 1
)"""

_WAITING = sa.text("handled IS false")
_LIVE = sa.text("is_active IS true")
# Name, table, columns, what else it says.
_NEW = (
    ("uq_seen_alerts_user_alert", "seen_alerts", ["user_id", "alert_id"], {"unique": True}),
    ("uq_chat_reports_waiting", "chat_reports", ["message_id", "reporter_id"],
     {"unique": True, "postgresql_where": _WAITING, "sqlite_where": _WAITING}),
    ("uq_featured_heroes_title", "featured_heroes", ["tmdb_id", "media_type"], {"unique": True}),
    ("ix_playback_sessions_live", "playback_sessions", ["id"], {"postgresql_where": _LIVE, "sqlite_where": _LIVE}),
)

# On the primary key.
_ON_ID = (
    "chat_messages", "chat_mutes", "chat_rooms", "doublon_cleanups", "emby_tmdb_index", "featured_heroes",
    "healthcheck_results", "ignored_doublons", "library_cache", "media_requests", "news", "news_reads",
    "notification_logs", "playback_completions", "playback_pause_events", "playback_sessions", "release_reminders",
    "request_blacklist", "request_quotas", "scheduler_tasks", "seasonal_events", "seasonal_progress", "seen_alerts",
    "settings", "subtitle_downloads", "subtitle_profiles", "ticket_replies", "tickets", "user_achievements",
    "user_list_contributors", "user_list_history", "user_list_items", "user_lists", "user_profiles",
    "user_rating_likes", "user_ratings", "users", "watch_parties", "watch_party_participants", "xp_boost_events",
)
# On the first column of a wider one.
_ON_A_FIRST_COLUMN = (
    ("account_sign_ins", "user_id"), ("help_article_translations", "article_id"), ("mk_event_invitations", "event_id"),
    ("news_reads", "news_id"), ("notification_channels", "channel_key"), ("playback_pause_events", "session_key"),
    ("playback_pause_events", "user_id"), ("playback_sessions", "user_id"), ("release_reminders", "user_id"),
    ("request_blacklist", "tmdb_id"), ("seasonal_progress", "event_id"), ("security_attempts", "ip"),
    ("security_attempts", "username"), ("seen_alerts", "user_id"), ("tmdb_runtime_cache", "tmdb_id"),
    ("user_achievements", "user_id"), ("user_list_contributors", "list_id"), ("user_list_items", "list_id"),
    ("user_login_history", "user_id"), ("user_preferences", "user_id"), ("user_rating_likes", "rating_id"),
    ("user_ratings", "user_id"), ("watch_party_participants", "party_id"), ("watchlist_scans", "scan_key"),
    ("xp_ledger", "user_id"),
)
_REPLACED = (*((table, "id") for table in _ON_ID), *_ON_A_FIRST_COLUMN)


def _is_replaced(inspector: sa.Inspector, table: str, column: str, name: str) -> bool:
    """Whether another index begins with this column: the database of an old installation may lack it."""
    others = [inspector.get_pk_constraint(table)["constrained_columns"]]
    others += [one["column_names"] for one in inspector.get_unique_constraints(table)]
    others += [
        one["column_names"] for one in inspector.get_indexes(table)
        if one["name"] != name and not any(said.endswith("_where") for said in one.get("dialect_options", {}))
    ]
    return any(columns[:1] == [column] for columns in others)


def upgrade() -> None:
    for statement in (_READ_TWICE, _REPORTED_TWICE, _FEATURED_TWICE, _SAID_IN_ANOTHER_LOUNGE, _OTHER_LOUNGES):
        op.execute(statement)
    for name, table, columns, more in _NEW:
        op.create_index(name, table, columns, if_not_exists=True, **more)

    # After: one of the new ones replaces that of the alerts read. Without a connection, every installation has them all.
    inspector = None if context.is_offline_mode() else sa.inspect(op.get_bind())
    for table, column in _REPLACED:
        name = f"ix_{table}_{column}"
        if inspector is None or _is_replaced(inspector, table, column, name):
            op.drop_index(name, table_name=table, if_exists=True)


def downgrade() -> None:
    for table, column in _REPLACED:
        op.create_index(f"ix_{table}_{column}", table, [column], if_not_exists=True)
    for name, table, _, _ in _NEW:
        op.drop_index(name, table_name=table, if_exists=True)

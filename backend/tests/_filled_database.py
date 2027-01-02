"""Made-up rows for every table, put in the database of a published version before its update.

A row may name a table or a column that the published version does not hold yet: it is left
out there. After a rename, keep both names, in ``KEPT`` too, until a version holding the new
one is published, and say it in ``MOVED``.
Ids start at 101, past the few rows the server creates by itself.

Also a program, which the check of the image runs in a container of either version, so
nothing here may come from the rest of the project:

    python3 _filled_database.py fill             # puts the rows in
    python3 _filled_database.py snapshot         # prints, as JSON, what an update has to keep
    python3 _filled_database.py losses < BEFORE  # prints what is missing from that snapshot
"""
import asyncio
import json
import sys
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

from sqlalchemy import (
    JSON,
    Column,
    Connection,
    Integer,
    MetaData,
    Table,
    func,
    insert,
    select,
    text,
    update,
)
from sqlalchemy.ext.asyncio import create_async_engine

NOW = datetime.now(UTC)


def ago(days: float) -> datetime:
    return NOW - timedelta(days=days)


# Other alphabets, an emoji, and names the update has to sort out: they differ only by a
# look-alike letter or by their case, or show the name of the account.
MEMBERS = {
    101: "Alice",
    102: "\u0410lice",  # Its first letter is Cyrillic.
    103: "Élodie d'Été",
    104: "ÉLODIE D'ÉTÉ",
    105: "Алиса",
    106: "Αλίκη",
    107: "アリス",
    108: "أليس",
    109: "Zoé 🎬",
    110: "member110",
    111: "Chloé",
    112: "CHLOÉ",
    114: "NOÉ",  # Before the one in office, and removed.
    115: "Noé",
}
ROLES = {101: "admin", 103: "moderator", 110: "admin", 111: "admin", 112: "admin", 114: "admin", 115: "admin"}
LEFT = {109, 114}  # Accounts removed by an administrator: their rows stay.
CHOSEN = {103: 200, 104: 250, 115: 100}  # Days since they picked their name: 104 did before 103.
TITLES = {11: "Test Movie", 12: "Un film d’essai : l'été", 13: "テスト映画"}


def _hour(days: float) -> str:
    return ago(days).strftime("%Y-%m-%dT%H")


def _play(row: int, member: int, tmdb_id: int, days: float, **more) -> dict:
    return {
        "id": row, "session_key": f"session-{row}", "user_id": f"emby-{member}", "user_name": MEMBERS[member],
        "item_id": f"item-{tmdb_id}", "item_name": TITLES[tmdb_id], "item_type": "Movie", "library_name": "Films",
        "client_name": "Test Client", "device_name": "Test Device", "play_method": "DirectPlay",
        "duration_ticks": 60_000_000_000, "position_ticks": 57_000_000_000, "started_at": ago(days),
        "last_seen_at": ago(days - 0.07), "ended_at": ago(days - 0.07), "is_active": False,
        "watched_seconds": 5700, "exclusive_seconds": 5700, "watched_by_hour": {_hour(days): 3600, _hour(days - 1 / 24): 2100},
        "last_tick_at": ago(days - 0.07), "last_tick_position_ticks": 57_000_000_000,
        "genres": "Drama,Comedy", "measured": True, "completed_at": ago(days - 0.07), **more,
    }


ROWS: dict[str, list[dict]] = {
    "users": [
        {
            "id": member, "username": f"member{member}", "hashed_password": "__no_local_password__",
            "is_active": member not in LEFT, "must_change_password": False, "created_at": ago(300), "updated_at": ago(10),
        }
        for member in MEMBERS
    ] + [{"id": 113, "username": "no-profile", "hashed_password": "x", "is_active": True, "must_change_password": True}],
    "user_profiles": [
        {
            "id": member, "user_id": member, "display_name": name, "bio": f"{name} — « bio »",
            "favorite_genres": [18, 35], "level": member - 101, "xp": (member - 101) * 250, "selected_badges": ["requester_1"],
            "role": ROLES.get(member, "viewer"), "language": "fr" if member % 2 else "en",
            "source": "emby", "emby_user_id": f"emby-{member}", "tags": ["été", "vip"],
            "account_active": member not in LEFT, "deleted_at": ago(6) if member in LEFT else None, "display_name_must_set": False,
            "display_name_changed_at": ago(CHOSEN[member]) if member in CHOSEN else None,
            "created_at": ago(300), "updated_at": ago(10), "last_seen_at": ago(1), "last_login_at": ago(1),
        }
        for member, name in MEMBERS.items()
    ],
    "user_preferences": [{"user_id": 101, "preferences": '{"theme": "dark", "accent": "indigo"}', "updated_at": ago(9)}],
    "user_login_history": [
        {"user_id": 101, "username": "member101", "source": "portal", "success": True, "ip": "192.0.2.10", "created_at": ago(1)},
        {"user_id": None, "username": "nobody", "source": "portal", "success": False, "ip": "192.0.2.11", "created_at": ago(2)},
    ],
    "security_attempts": [{"ip": "192.0.2.11", "username": "nobody", "scope": "portal", "success": 0, "created_at": ago(2)}],
    "security_blocks": [{"ip": "192.0.2.12", "scope": "portal", "permanent": 1, "reason": "Test", "created_at": ago(5)}],
    "admin_audit_log": [
        {"admin_user_id": 101, "target_user_id": 109, "action": "user.disable", "payload": {"why": "essai"}, "created_at": ago(8)},
    ],
    "account_sign_ins": [{"user_id": 101, "name": "member101", "device": "Test Browser", "first_seen_at": ago(20)}],
    "closed_sessions": [{"sid": "a-sign-in-that-is-over", "expires_at": NOW + timedelta(days=30)}],
    "settings": [{"key": "portal.app_name", "value": "Ciné d’Alice", "updated_at": ago(200)}],
    "notification_channels": [{"channel_key": "essai", "data": '{"enabled": false}', "updated_at": ago(50)}],
    "notification_logs": [{"event_type": "test", "channel": "discord", "title": "Essai", "status": "sent", "sent_at": ago(4)}],
    "seen_alerts": [{"user_id": 101, "alert_id": "alert-1", "seen_at": ago(3)}],
    "library_cache": [{"lib_id": "lib-1", "name": "Films", "collection_type": "movies", "total_items": 3, "updated_at": ago(1)}],
    "library_titles": [
        {"library_id": "lib-1", "item_id": f"item-{tmdb_id}", "item_type": "Movie", "name": title, "tmdb_id": tmdb_id, "arrived_at": ago(1), "missed_readings": 0}
        for tmdb_id, title in TITLES.items()
    ],
    "emby_tmdb_index": [
        {"emby_item_id": f"item-{tmdb_id}", "tmdb_id": tmdb_id, "media_type": "movie", "title": title, "updated_at": ago(1)}
        for tmdb_id, title in TITLES.items()
    ],
    "removed_titles": [
        {"emby_item_id": "item-0", "tmdb_id": 10, "media_type": "movie", "title": "Test Gone", "production_year": 1999, "removed_at": ago(30)},
    ],
    "tmdb_runtime_cache": [{"tmdb_id": 11, "media_type": "movie", "runtime": 100, "fetched_at": ago(1)}],
    "playback_sessions": [
        _play(101, 101, 11, 40),
        _play(102, 101, 12, 39.99),  # Overlaps the one above, on another screen.
        _play(103, 105, 13, 3, item_type="Episode", series_name="テスト", season_number=1, episode_number=2),
        _play(104, 107, 11, 2, completed_at=None, watched_seconds=600, exclusive_seconds=600, watched_by_hour=None),
        # Statistics merged while the collector counted the title: its count, below, stayed behind.
        _play(106, 111, 12, 7),
        # As an old version wrote them, or an import: next to nothing is known.
        {"id": 105, "session_key": "session-105", "user_id": "gone", "user_name": "", "item_id": "item-0", "item_name": "", "item_type": ""},
    ],
    "playback_completions": [
        {
            "id": session, "session_id": session, "user_id": f"emby-{member}", "user_name": MEMBERS[member],
            "item_id": f"item-{tmdb_id}", "item_type": "Movie", "item_name": TITLES[tmdb_id], "library_name": "Films",
            "runtime_seconds": 6000, "watched_seconds": 5700, "completed_at": ago(days - 0.07), "source": source,
        }
        for session, member, tmdb_id, days, source in [
            (101, 101, 11, 40, "live"), (102, 101, 12, 39.99, "live"), (103, 105, 13, 3, "history"), (106, 107, 12, 7, "live"),
        ]
    ],
    "playback_pause_events": [
        {
            "session_key": "session-101", "user_id": "emby-101", "user_name": "Alice", "item_id": "item-11",
            "item_name": "Test Movie", "item_type": "Movie", "pause_started_at": ago(39.97), "duration_seconds": 60,
        },
    ],
    "finished_series": [
        {"user_id": 105, "series_key": "tmdb:14", "season_number": 0, "series_name": "テスト", "plays": ["session-103"], "kept_at": ago(2)},
    ],
    "full_recalc_undo": [
        {
            "user_id": 105, "as_of": ago(2), "written_at": ago(2), "decorations": {"selected_title": ["portal.achievements.curator", None]},
            "xp_removed": [[7, "watch_movie", "item-13:2026-03-10", 10, "2026-03-10T21:00:00+00:00"]], "xp_added": [],
            "trophies": {"movie_buff_1": [None, {"unlocked": True, "unlocked_at": None, "progress": 10}]},
        },
    ],
    "series_outlines": [
        {"tmdb_id": 14, "seasons": {"1": [1, 2]}, "asked_at": ago(2)}, {"tmdb_id": 15, "seasons": None, "asked_at": ago(2)},
    ],
    "xp_ledger": [
        {"user_id": member, "action": action, "reference": reference, "xp": 50, "created_at": ago(5)}
        for member in MEMBERS
        for action, reference in (("watch_movie", f"item-11:{ago(5):%Y-%m-%d}"), ("daily_login", f"{ago(5):%Y-%m-%d}"))
    ],
    "xp_boost_events": [{"name": "Week-end d’essai", "multiplier": 2.0, "starts_at": ago(30), "ends_at": ago(28), "enabled": True}],
    "media_requests": [
        # None is in the index of the library: the server would soon mark it as available.
        {
            "id": 101 + index, "user_id": member, "tmdb_id": tmdb_id, "media_type": "tv" if status == "available" else "movie",
            "title": f"Test Request {tmdb_id}", "status": status, "requested_seasons": [1, 2] if status == "available" else None,
            "created_at": ago(20), "updated_at": ago(15),
        }
        for index, (member, status, tmdb_id) in enumerate([(101, "pending", 21), (105, "approved", 22), (107, "available", 23)])
    ],
    "achievements": [
        {
            "id": "requester_1", "category": "essai", "name_key": "essai", "description_key": "essai", "icon": "essai",
            "condition_type": "essai",
        },
    ],
    "user_achievements": [
        {"id": 101, "user_id": 101, "achievement_id": "requester_1", "progress": 1, "unlocked": True, "unlocked_at": ago(20)},
        {"id": 102, "user_id": 104, "achievement_id": "requester_1"},  # Who asked for nothing yet.
    ],
    "scheduler_tasks": [{"key": "essai", "label": "Essai", "interval_sec": 3600}],
    "request_quotas": [{"user_id": 101, "month": NOW.strftime("%Y-%m"), "used": 1, "max_allowed": 5, "updated_at": ago(1)}],
    "request_blacklist": [{"tmdb_id": 99, "media_type": "movie", "title": "Test Refused", "requesters": [101], "blocked_at": ago(9)}],
    "release_reminders": [
        {"user_id": 101, "tmdb_id": 12, "media_type": "movie", "title": "テスト映画", "release_date": NOW + timedelta(days=60)},
    ],
    "series_follows": [{"user_id": 101, "tmdb_id": 13, "title": "テスト", "created_at": ago(6)}],
    "followed_series": [{"tmdb_id": 13, "known_episodes": {"1": [1, 2]}}],
    "user_ratings": [
        {"id": 101, "user_id": 101, "tmdb_id": 11, "media_type": "movie", "rating": 5, "review": "Très bien — 👍", "created_at": ago(7)},
    ],
    "user_rating_likes": [{"rating_id": 101, "user_id": 105}],
    "user_lists": [
        {"id": 101, "user_id": 101, "name": "À voir", "description": "Été", "genres": [18], "created_at": ago(60)},
        {"id": 102, "user_id": 107, "name": "見たい", "privacy": "collaborative", "created_at": ago(60)},
    ],
    "user_list_items": [
        {"list_id": 101, "tmdb_id": tmdb_id, "media_type": "movie", "title": title, "added_by_user_id": 101, "added_at": ago(50)}
        for tmdb_id, title in TITLES.items()
    ],
    "user_list_contributors": [{"list_id": 102, "user_id": 105, "added_at": ago(40)}],
    "user_list_history": [{"list_id": 101, "user_id": 101, "action": "updated", "tmdb_id": 11, "extra": {"n": 1}, "created_at": ago(50)}],
    "chat_rooms": [{"id": 101, "type": "lounge", "name": "lounge", "created_at": ago(100)}],
    "chat_messages": [
        {"id": member, "room_id": 101, "user_id": member, "content": f"{name} : bonjour 👋 <b>&amp;</b>", "created_at": ago(2)}
        for member, name in MEMBERS.items()
    ] + [{"id": 113, "room_id": 101, "user_id": None, "content": "Compte effacé", "created_at": ago(2)}],
    "chat_reports": [{"message_id": 104, "reporter_id": 101, "reason": "Essai", "created_at": ago(1)}],
    "chat_mutes": [{"user_id": 104, "muted_until": NOW + timedelta(days=30), "reason": "Essai"}],
    "tickets": [
        {
            "id": 101, "user_id": 105, "tmdb_id": 11, "media_title": "Test Movie", "media_type": "movie",
            "issue_type": "audio", "description": "Пробный запрос", "selected_seasons": [1], "created_at": ago(6),
        },
    ],
    "ticket_replies": [{"ticket_id": 101, "user_id": 101, "content": "Réponse", "created_at": ago(5)}],
    "feedback_reports": [{"reporter_user_id": 101, "title": "Essai", "description": "Ça marche", "tags": ["ui"], "created_at": ago(3)}],
    "mk_notifications": [{"user_id": 101, "type": "request_approved", "payload": {"title": "Test Movie"}, "created_at": ago(4)}],
    "news": [
        {"id": 101, "author_id": 101, "title": "Nouveautés", "content": "<p>Été</p>", "created_at": ago(12)},
        {"id": 102, "author_id": None, "title": "Bientôt", "content": "", "start_at": NOW + timedelta(days=30), "created_at": ago(1)},
    ],
    "help_articles": [
        {"id": 101, "slug": "essai", "category": "essai", "created_at": ago(80), "updated_at": ago(80)},
        {"id": 102, "slug": "vide", "category": "essai", "created_at": ago(80), "updated_at": ago(2), "deleted_at": ago(2)},
    ],
    "help_article_translations": [
        {"article_id": 101, "lang": "fr", "title": "Essai", "body_html": "<p>Écrit ici</p>", "updated_at": ago(80)},
    ],
    "news_reads": [{"news_id": 101, "user_id": 101, "read_at": ago(11)}],
    "news_activity": [
        {
            "news_id": 101, "user_id": 101, "seen_at": ago(11), "opens": 2, "first_opened_at": ago(11),
            "last_opened_at": ago(10), "reaction": "love", "reacted_at": ago(10),
        },
        {"news_id": 101, "user_id": 105, "seen_at": ago(9), "opens": 0},
    ],
    "polls": [
        {
            "id": 101, "author_id": 101, "question": "Quel film ?", "options": ["Comédie", "Drame"], "free_text": True,
            "multiple": True, "anonymous": False, "results_visible": True, "names_visible": True, "audience": "everyone",
            "revision": 2, "ballots": [], "result_days": 7, "ends_at": ago(3), "created_at": ago(10),
        },
        {
            "id": 102, "author_id": None, "question": "Votre film préféré ?", "options": [], "free_text": True,
            "multiple": False, "anonymous": True, "results_visible": True, "names_visible": False, "audience": "everyone",
            "revision": 1, "ballots": [{"tag": "0" * 32, "picks": [0], "text": "Un western 🎬"}], "result_days": None,
            "ends_at": NOW + timedelta(days=20), "created_at": ago(10),
        },
    ],
    "poll_answers": [
        {"id": 101, "poll_id": 101, "user_id": 105, "value": {"picks": [0, 2], "text": "Un muet"}, "xp_due": False},
        {"id": 102, "poll_id": 102, "user_id": 103, "proof": "0" * 64, "xp_due": True},
    ],
    "featured_heroes": [{"tmdb_id": 11, "media_type": "movie", "title": "Test Movie", "added_by": 101, "created_at": ago(12)}],
    "mk_events": [
        {
            "id": 101, "creator_user_id": 101, "title": "Soirée d’essai", "kind": "marathon", "tmdb_ids": [11, 12],
            "scheduled_at": ago(15), "status": "ended", "created_at": ago(20),
        },
    ],
    "mk_event_invitations": [{"event_id": 101, "user_id": 105, "status": "accepted", "seat_index": 1, "invited_at": ago(19)}],
    "mk_event_messages": [{"event_id": 101, "user_id": 105, "content": "Привет", "sent_at": ago(15)}],
    "seasonal_events": [{"id": 101, "name": "Été", "start_date": ago(120), "end_date": ago(30), "genre_filter": [18], "created_by": 101}],
    "seasonal_progress": [{"event_id": 101, "user_id": 101, "progress": 3, "completed": True}],
    "watch_parties": [{"id": 101, "host_user_id": 101, "title": "Essai", "tmdb_id": 11, "scheduled_at": ago(9), "chat_room_id": 101}],
    "watch_party_participants": [{"party_id": 101, "user_id": 105, "joined_at": ago(9)}],
    "healthcheck_results": [{"item_id": "item-11", "item_name": "Test Movie", "item_type": "Movie", "issues": "[]", "severity": "warning", "scanned_at": ago(1)}],
    "ignored_doublons": [{"doublon_key": "movie-11", "title": "Test Movie", "ignored_at": ago(9)}],
    "doublon_cleanups": [{"title": "Test Movie", "filename": "Test Movie (2024).mkv", "size_bytes": 5_000_000_000, "created_at": ago(9)}],
    "subtitle_profiles": [{"name": "Français", "is_default": True, "languages": '["fr", "en"]', "created_at": ago(90)}],
    "subtitle_downloads": [
        {
            "emby_item_id": "item-11", "media_name": "Test Movie", "os_file_id": 1, "language": "fr",
            "destination": "/media/Test Movie (2024)/Test Movie (2024).fr.srt", "downloaded_at": ago(9),
        },
    ],
    "watchlist_scans": [{"scan_key": "essai", "data": "{}", "updated_at": ago(1)}],
    "push_subscriptions": [{"user_id": 101, "endpoint": "https://push.example.com/1", "p256dh": "key", "auth": "secret"}],
    "push_windows": [{"user_id": 101, "kind": "messages", "closes_at": ago(1), "waiting": [1]}],
    "user_notification_settings": [
        {"user_id": 101, "situations": {"news": False}, "quiet_enabled": True, "quiet_from": time(22), "summary_from": date(2026, 1, 1)},
    ],
    "adult_marks": [{"id": 101, "tmdb_id": 99, "media_type": "movie", "title": "Test Refused", "status": "confirmed", "created_at": ago(9)}],
    "adult_mark_reports": [{"mark_id": 101, "user_id": 101, "created_at": ago(9)}],
    "adult_signals": [{"tmdb_id": 99, "media_type": "movie", "is_adult": True, "genreless": False, "asked_at": ago(1), "asked_in": "fr-FR"}],
    "file_gestures": [
        {
            "id": "00000000-0000-4000-8000-000000000101", "user_id": 101, "origin": "person", "kind": "rename", "status": "done",
            "asked_at": ago(1), "ended_at": ago(1), "total": 1, "done": 1,
        },
    ],
    "file_gesture_lines": [
        {
            "gesture_id": "00000000-0000-4000-8000-000000000101", "rank": 0, "result": "done",
            "line": {
                "files": [
                    {"before": "/media/films/old.mkv", "after": "/media/films/Test Movie (2020).mkv", "via": None, "was": [5, 1.5], "now": [5, 1.5]},
                ],
                "is_folder": False, "left": [], "replaced": [], "made": [], "around": [1], "blocker": None, "asked": "/media/films/old.mkv",
                "of_rank": None, "leaves": [],
            },
        },
    ],
}

# Written by a server as it starts, from its own code but for the pace an administrator gives a
# task: free to change where one runs, which it does not between two migrations.
CATALOGUES = {"alembic_version", "achievements", "scheduler_tasks"}

# What the migrations change on purpose in the rows above: the new value of each one, by its id.
# An entry goes once a version that holds its migration is published.
ON_PURPOSE = {
    # 069: everyone starts at level 1.
    "user_profiles.level": {"101": "1"},
    # A name to choose again: it reads as an older choice (072), is a sign-in name nobody
    # picked (076), or is worn by staff, by the one in service rather than the other (077).
    "user_profiles.display_name_must_set": dict.fromkeys(("102", "103", "110", "112", "114"), "True"),
    # 083: a trophy won before the bell told of them is no news.
    "user_achievements.notified": {"101": "True"},
}

# The lines the migrations add on purpose to a text, by column. They go as those of ``ON_PURPOSE``.
ADDED: dict[str, tuple[str, ...]] = {
    # 112: the privacy text says what is kept of the news and of the polls.
    "settings.value": (
        "  <li>Actualités vues et ouvertes, avec les dates et le nombre d'ouvertures, et vos réactions : les administrateurs les voient avec votre nom</li>\n",
        "  <li>Réponses aux sondages, sans lien avec votre nom quand le sondage est anonyme</li>\n",
        "  <li>News you saw and opened, with the dates and how many times, and your reactions: the administrators see them with your name</li>\n",
        "  <li>Poll answers, with no link to your name when the poll is anonymous</li>\n", ", lecture des actualités", ", readership of the news",
    ),
}

# The tables and the columns the migrations rename, "table" or "table.column", with their new name, or None for what they
# take away: anything else that is gone is a loss. An entry goes with those of ``ON_PURPOSE``, which use the new names.
MOVED: dict[str, str | None] = {}

# What members wrote or earned, and a running server leaves alone: all the check of the image
# compares. The replay of the migrations, where no server runs, compares every column.
KEPT = {
    "users": ["username", "hashed_password", "is_active"],
    "user_profiles": ["user_id", "bio", "emby_user_id", "role", "deleted_at"],
    "user_achievements": ["user_id", "achievement_id", "progress", "unlocked"],
    "finished_series": ["user_id", "series_key", "season_number", "series_name", "plays"],
    "full_recalc_undo": ["as_of", "xp_removed", "trophies"],
    "xp_ledger": ["user_id", "action", "reference", "xp"],
    "playback_sessions": ["user_id", "item_name", "started_at", "watched_seconds"],
    "playback_completions": ["user_id", "item_id", "completed_at", "watched_seconds"],
    "media_requests": ["user_id", "tmdb_id", "title", "status"],
    "user_lists": ["user_id", "name", "description"],
    "user_list_items": ["list_id", "tmdb_id", "title"],
    "user_ratings": ["user_id", "rating", "review"],
    "chat_messages": ["user_id", "content"],
    "poll_answers": ["user_id", "value"],
    "tickets": ["user_id", "description"],
    "ticket_replies": ["user_id", "content"],
}


def _tables(connection: Connection) -> dict[str, Table]:
    metadata = MetaData()
    metadata.reflect(connection)
    return dict(metadata.tables)


def fill(connection: Connection) -> None:
    tables = _tables(connection)
    for name, rows in ROWS.items():
        if name not in tables:
            print(f"{name}: not in this version")
            continue
        table = tables[name]
        for row in rows:
            known = {column: value for column, value in row.items() if column in table.c}
            # A trophy the server already put there is its own.
            if "id" not in row or not connection.scalar(select(table.c.id).where(table.c.id == row["id"])):
                connection.execute(insert(table).values(known))
        if connection.dialect.name == "postgresql" and "id" in table.c and isinstance(table.c.id.type, Integer):
            # The next ids of the server start after the ones brought here.
            connection.execute(text(f"SELECT setval(pg_get_serial_sequence('{name}', 'id'), (SELECT max(id) FROM {name}))"))


# What a column at rest is given, by the type of its values: the first one that is not its default.
OTHERS = {
    bool: (True, False), int: (1, 0), float: (1.5, 2.5), str: ("1", "2"),
    datetime: (ago(3),), date: (date(2026, 1, 1),), time: (time(5), time(6)),
}


def _default(column: Column | None) -> str:
    given = None if column is None else column.default or column.server_default
    return str(getattr(given, "arg", None)).lower()


def _other(connection: Connection, column: Column, default: str) -> object:
    if column.foreign_keys:
        [key, *_] = column.foreign_keys
        return connection.scalar(select(func.min(key.column)))
    if isinstance(column.type, JSON):
        return [1]
    return next(value for value in OTHERS[column.type.python_type] if str(value).lower() != default)


def fill_what_rests(connection: Connection, models: MetaData) -> list[str]:
    """Give the first row of each table a value in the columns that all of them leave empty or
    at their default: a migration that empties one, or puts its default back, would go unseen.
    A server would not know what to do with these values. A constraint that refuses one, or a
    migration that cannot read it, needs a value of its own in ``ROWS``."""
    filled = []
    for name, table in _tables(connection).items():
        known = models.tables[name].c if name in models.tables else {}
        key = table.primary_key.columns[0]
        rows = connection.execute(select(table).order_by(key)).mappings().all()
        values = {}
        for column in table.c if rows else ():
            default = _default(known.get(column.name))
            if not column.primary_key and {str(row[column.name]).lower() for row in rows} <= {"none", default}:
                values[column.name] = _other(connection, column, default)
        if values:
            connection.execute(update(table).where(key == rows[0][key.name]).values(values))
            filled += [f"{name}.{column}" for column in values]
    return filled


def snapshot(connection: Connection, *, every_column: bool = False) -> dict[str, dict[str, dict[str, str]]]:
    """The values to keep of every row, by table, key and column."""
    found = {}
    for name, table in _tables(connection).items():
        kept = [column.name for column in table.c if every_column or column.name in KEPT.get(name, [])]
        rows = connection.execute(select(*table.primary_key.columns, *(table.c[column] for column in kept)))
        found[name] = {str(key): dict(zip(kept, map(str, values), strict=True)) for key, *values in rows}
    return found


def _where_expected(before: dict) -> dict:
    """A snapshot under the names the migrations give, without what they take away on purpose."""
    expected = {}
    for table, rows in before.items():
        if name := MOVED.get(table, table):
            expected[name] = {
                key: {new: value for old, value in values.items() if (new := MOVED.get(f"{table}.{old}", old))}
                for key, values in rows.items()
            }
    return expected


def _without_added(column: str, text: str) -> str:
    for line in ADDED.get(column, ()):
        text = text.replace(line, "")
    return text


def losses(before: dict, after: dict, *, free: set[str] = CATALOGUES) -> list[str]:
    """What an update should have kept: rows, and their values but for ``ON_PURPOSE`` and ``ADDED``.
    New rows and new columns are fine, and so is whatever happens to the ``free`` tables."""
    before, found = _where_expected(before), []
    for name in sorted(before.keys() - free):
        rows = after.get(name, {})
        gone = [key for key in before[name] if key not in rows]
        found += [f"{name}: {len(gone)} rows gone, {gone[:5]}"] if gone else []
        changed: dict[str, dict[str, str]] = {}
        for key, values in before[name].items():
            for column, value in values.items() if key in rows else ():
                now = rows[key].get(column, "no such column any more")
                wanted = (value, ON_PURPOSE.get(f"{name}.{column}", {}).get(key))
                if now not in wanted and _without_added(f"{name}.{column}", now) != value:
                    changed.setdefault(f"{name}.{column}", {})[key] = now
        found += [f"{column}: {len(new)} rows changed, {dict(list(new.items())[:5])}" for column, new in changed.items()]
    return found


async def _main(command: str, password: str) -> None:
    engine = create_async_engine(f"postgresql+asyncpg://mediakeeper:{password}@127.0.0.1:5432/mediakeeper_db")
    async with engine.begin() as connection:
        if command == "fill":
            await connection.run_sync(fill)
        else:
            held = await connection.run_sync(snapshot)
            print(json.dumps(held) if command == "snapshot" else "\n".join(losses(json.load(sys.stdin), held)))
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(_main(sys.argv[1], Path("/data/.pg_password").read_text().strip()))

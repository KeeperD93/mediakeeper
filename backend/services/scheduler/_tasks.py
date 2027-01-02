"""Task definitions — label, default interval, handler."""
from core.instance_role import is_production_instance

from ._handlers import (
    _handler_backup,
    _handler_cleanup_available_requests,
    _handler_clear_image_cache,
    _handler_duplicates,
    _handler_duplicates_trash,
    _handler_emby_accounts_check,
    _handler_emby_full_scan,
    _handler_emby_recent_scan,
    _handler_emby_refresh,
    _handler_event_room_opening,
    _handler_expire_users,
    _handler_feedback_purge,
    _handler_fulfill_requests,
    _handler_gdpr_purge,
    _handler_healthcheck,
    _handler_library_notifications,
    _handler_log_cleanup,
    _handler_notification_summary,
    _handler_notifications,
    _handler_poll_xp,
    _handler_portal_announcements,
    _handler_progress_notifications,
    _handler_quota_recompute,
    _handler_subtitle_auto,
    _handler_watchlist,
)

# default_sec = same duration as the former task hardcoded in main.py
# For tasks without an equivalent (duplicates, emby_refresh): off by default
# acts_outside = the run changes the media server, writes outside the instance's own
# data, or tells members or Discord something. A task that only reads the library is
# not one: the administrators it tells get the bell, never a phone (may_reach_outside).
# asks_emby = the run has nothing to do while Emby is away: it waits for it, in error.
TASK_DEFINITIONS: dict[str, dict] = {
    "watchlist_scan": {
        "label":       "Scan Watchlist",
        "label_key":   "scheduler.tasks.watchlist_scan",
        "asks_emby":   True,
        "default_sec": 86400,   # 24h
        "default_on":  True,
        "acts_outside": False,
        "handler":     _handler_watchlist,
        "description": "scheduler.watchlist_check",
    },
    "log_cleanup": {
        "label":       "Log cleanup & collection",
        "label_key":   "scheduler.tasks.log_cleanup",
        "default_sec": 3600,    # 1h
        "default_on":  True,
        "acts_outside": False,
        "handler":     _handler_log_cleanup,
        "description": "scheduler.log_rotation",
    },
    "notifications": {
        "label":       "Send notifications",
        "label_key":   "scheduler.tasks.notifications",
        "default_sec": 60,      # 1 min
        "default_on":  True,
        "acts_outside": True,
        "handler":     _handler_notifications,
        "description": "scheduler.notifications",
    },
    "duplicates_scan": {
        "label":       "Duplicate detection",
        "label_key":   "scheduler.tasks.duplicates_scan",
        "asks_emby":   True,
        "default_sec": 86400,
        "default_on":  False,
        "acts_outside": False,
        "handler":     _handler_duplicates,
        "description": "scheduler.duplicates",
    },
    "duplicates_trash": {
        "label":       "Empty the trash",
        "label_key":   "scheduler.tasks.duplicates_trash",
        "default_sec": 86400,   # Counts one day at most at each run: less often, files
                                # stay longer than the page says, never the other way.
        "default_on":  True,
        "acts_outside": True,   # Deletes files of the media folders.
        "handler":     _handler_duplicates_trash,
        "description": "scheduler.duplicates_trash",
    },
    "emby_refresh": {
        "label":       "Refresh Emby library",
        "label_key":   "scheduler.tasks.emby_refresh",
        "asks_emby":   True,
        "default_sec": 3600,
        "default_on":  False,
        "acts_outside": True,
        "handler":     _handler_emby_refresh,
        "description": "scheduler.library_scan",
    },
    "backup_auto": {
        "label":       "Automatic backup",
        "label_key":   "scheduler.tasks.backup_auto",
        "default_sec": 86400,
        "default_on":  False,
        "acts_outside": True,
        "handler":     _handler_backup,
        "description": "scheduler.backup",
    },
    "fulfill_requests": {
        "label":       "Mark fulfilled requests available",
        "label_key":   "scheduler.tasks.fulfill_requests",
        "asks_emby":   True,    # Which episodes are there, series after series.
        "default_sec": 300,     # 5 min, the pace of the recent Emby scan
                                # that indexes new titles.
        "default_on":  True,
        "acts_outside": True,
        "handler":     _handler_fulfill_requests,
        "description": "scheduler.fulfill_requests",
    },
    # Id from the former deletion job, kept: installs store it with their schedule.
    "cleanup_available_requests": {
        "label":       "Auto-archive available requests",
        "label_key":   "scheduler.tasks.cleanup_available_requests",
        "default_sec": 86400,   # 24h
        "default_on":  True,    # Gated by ``requests.auto_cleanup_days``:
                                # harmless when 0 (early return, no query).
        "acts_outside": False,
        "handler":     _handler_cleanup_available_requests,
        "description": "scheduler.cleanup_available_requests",
    },
    "emby_recent_scan": {
        "label":       "Emby Recently Added Scan",
        "label_key":   "scheduler.tasks.emby_recent_scan",
        "asks_emby":   True,
        "default_sec": 300,     # 5 min
        "default_on":  True,
        "acts_outside": False,
        "handler":     _handler_emby_recent_scan,
        "description": "scheduler.emby_recent_scan",
    },
    "emby_full_scan": {
        "label":       "Emby Full Library Scan",
        "label_key":   "scheduler.tasks.emby_full_scan",
        "asks_emby":   True,
        "default_sec": 7200,    # 2h
        "default_on":  True,
        "acts_outside": False,
        "handler":     _handler_emby_full_scan,
        "description": "scheduler.emby_full_scan",
    },
    "healthcheck_scan": {
        "label":       "Library health scan",
        "label_key":   "scheduler.tasks.healthcheck_scan",
        "asks_emby":   True,
        "default_sec": 86400,
        "default_on":  False,
        "acts_outside": False,
        "handler":     _handler_healthcheck,
        "description": "scheduler.healthcheck",
    },
    "subtitle_auto": {
        "label":       "Auto-download subtitles",
        "label_key":   "scheduler.tasks.subtitle_auto",
        "asks_emby":   True,
        "default_sec": 300,     # 5 min
        "default_on":  False,
        "acts_outside": True,
        "handler":     _handler_subtitle_auto,
        "description": "scheduler.subtitle_auto",
    },
    "expire_users": {
        "label":       "Expire user accounts",
        "label_key":   "scheduler.tasks.expire_users",
        "default_sec": 900,     # 15 min — short enough to feel automatic
                                # without flooding Emby with policy PATCHs.
        "default_on":  True,    # Security-critical: ON by default.
        "acts_outside": True,
        "handler":     _handler_expire_users,
        "description": "scheduler.expire_users",
    },
    "emby_accounts_check": {
        "label":       "Check Emby accounts",
        "label_key":   "scheduler.tasks.emby_accounts_check",
        "asks_emby":   True,
        "default_sec": 3600,    # 1h: a member blocked on Emby has nothing open here
                                # after one check, a removed one after two.
        "default_on":  True,
        # Reads the media server, and closes sessions of this instance alone.
        "acts_outside": False,
        "handler":     _handler_emby_accounts_check,
        "description": "scheduler.emby_accounts_check",
    },
    "feedback_purge": {
        "label":       "Purge rejected feedback",
        "label_key":   "scheduler.tasks.feedback_purge",
        "default_sec": 86400,   # 24h
        "default_on":  True,    # No-op when the rejected bin is empty — a report
                                # only lands there after an admin rejects it.
        "acts_outside": False,
        "handler":     _handler_feedback_purge,
        "description": "scheduler.feedback_purge",
    },
    "gdpr_purge": {
        "label":       "GDPR purge of pending deletions",
        "label_key":   "scheduler.tasks.gdpr_purge",
        "default_sec": 86400,   # 24h
        "default_on":  True,    # Gated by ``gdpr.enabled``: harmless
                                # when off (early return, no query).
        "acts_outside": False,
        "handler":     _handler_gdpr_purge,
        "description": "scheduler.gdpr_purge",
    },
    "quota_auto_recompute": {
        "label":       "Auto request-quota recompute",
        "label_key":   "scheduler.tasks.quota_auto_recompute",
        "default_sec": 3600,    # Hourly check; ``daily_cadence`` lets the
                                # scheduled run fire once per calendar day.
        "default_on":  True,    # Gated: scheduled run fires once a day, no-op
                                # when disabled via quota.auto.enabled or with
                                # no auto rows.
        "acts_outside": False,
        "handler":     _handler_quota_recompute,
        # Daily cadence: the hourly interval tick fires the engine at most once
        # per local calendar day (first tick after midnight) — drift-proof vs
        # the monotonic timer. A manual "Run Now" force-run bypasses it.
        "daily_cadence": True,
        "description": "scheduler.quota_auto_recompute",
    },
    "progress_notifications": {
        "label":       "Progression notifications",
        "label_key":   "scheduler.tasks.progress_notifications",
        "default_sec": 3600,    # Hourly: a boost that opens at noon is news
                                # at noon, not at the next midnight.
        "default_on":  True,
        "acts_outside": True,
        "handler":     _handler_progress_notifications,
        "description": "scheduler.progress_notifications",
    },
    "library_notifications": {
        "label":       "Library arrival notifications",
        "label_key":   "scheduler.tasks.library_notifications",
        "default_sec": 300,     # 5 min, the pace of the recent Emby scan that
                                # indexes new titles: nothing to read faster.
        "default_on":  True,
        "acts_outside": True,
        "handler":     _handler_library_notifications,
        "description": "scheduler.library_notifications",
    },
    "event_room_opening": {
        "label":       "Movie night reminders",
        "label_key":   "scheduler.tasks.event_room_opening",
        "default_sec": 60,      # Every minute: the reminder is due at a set
                                # time, a quarter of an hour before the start.
        "default_on":  True,
        "acts_outside": True,
        "handler":     _handler_event_room_opening,
        "description": "scheduler.event_room_opening",
    },
    "notification_summary": {
        "label":       "Daily notification summary",
        "label_key":   "scheduler.tasks.notification_summary",
        "default_sec": 60,      # Every minute: each member picks their own hour, and
                                # an idle pass is two short queries.
        "default_on":  True,
        # Tells the members something: a test instance leaves it to its administrators.
        "acts_outside": True,
        "handler":     _handler_notification_summary,
        "description": "scheduler.notification_summary",
    },
    "portal_announcements": {
        "label":       "Portal announcements",
        "label_key":   "scheduler.tasks.portal_announcements",
        "default_sec": 300,     # 5 min: what falls due at a set time is told
                                # within minutes, and an idle pass costs little.
        "default_on":  True,
        "acts_outside": True,
        "handler":     _handler_portal_announcements,
        "description": "scheduler.portal_announcements",
    },
    "poll_xp": {
        "label":       "XP of the polls",
        "label_key":   "scheduler.tasks.poll_xp",
        "default_sec": 300,     # 5 min: the members were promised their XP at the end.
        "default_on":  True,
        # Apart from the announcements, which tell the members something: a test instance
        # holds those, and whoever turns them off still owes what a poll promised.
        "acts_outside": False,
        "handler":     _handler_poll_xp,
        "description": "scheduler.poll_xp",
    },
    "clear_image_cache": {
        "label":       "Clear image cache",
        "label_key":   "scheduler.tasks.clear_image_cache",
        "default_sec": 604800,  # 7 days
        "default_on":  False,   # Opt-in: no automatic purge until the
                                # admin sets a schedule, the disk has
                                # no size cap by design.
        "acts_outside": False,
        "handler":     _handler_clear_image_cache,
        "description": "scheduler.clear_image_cache",
    },
}


def held_back(key: str) -> bool:
    """Whether this task only runs here once an administrator confirms it.

    Never on a production instance. A task that does not say what it does is held.
    """
    return not is_production_instance() and TASK_DEFINITIONS.get(key, {}).get("acts_outside", True)

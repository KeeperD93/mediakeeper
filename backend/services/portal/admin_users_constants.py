"""Constants for the premium admin "Users" page.

Centralised so that the API schema, the role preset application and
the front constants stay in sync. Keys mirror columns added by migration
``035_users_premium_management`` (and ``can_report_feedback`` by 061).
"""

ROLE_VIEWER = "viewer"
ROLE_MODERATOR = "moderator"
ROLE_ADMIN = "admin"
ROLES = (ROLE_VIEWER, ROLE_MODERATOR, ROLE_ADMIN)
# Pydantic ``pattern`` accepting exactly the roles above.
ROLE_PATTERN = f"^({'|'.join(ROLES)})$"

# Granular permission flag names — every entry maps to a column on
# ``UserProfile``. Adding one means: 1) new column in a migration,
# 2) new key here, 3) new entry in ``ROLE_PRESETS`` for each role.
PERMISSION_KEYS = (
    "can_chat",
    "can_portal",
    "can_problems",
    "can_lists",
    "can_report_feedback",
)

# Default permission set applied when an admin switches a user's role.
# Individual flags can be overriden afterwards via the permissions tab.
ROLE_PRESETS: dict[str, dict[str, bool]] = {
    ROLE_VIEWER: {
        "can_chat": True,
        "can_portal": True,
        "can_problems": True,
        "can_lists": True,
        "can_report_feedback": False,
    },
    ROLE_MODERATOR: {
        "can_chat": True,
        "can_portal": True,
        "can_problems": True,
        "can_lists": True,
        "can_report_feedback": False,
    },
    ROLE_ADMIN: {
        "can_chat": True,
        "can_portal": True,
        "can_problems": True,
        "can_lists": True,
        "can_report_feedback": False,
    },
}

# Source of an account: imported from Emby, or created locally in
# MediaKeeper for an administrator, meant to stay unlinked from Emby.
SOURCE_EMBY = "emby"
SOURCE_LOCAL = "local"
SOURCES = (SOURCE_EMBY, SOURCE_LOCAL)

# What the Emby link screens say of an account (``emby_link_holders``).
ACCOUNT_ACTIVE = "active"
ACCOUNT_NEVER_ACTIVATED = "never_activated"
ACCOUNT_EXPIRED = "expired"
ACCOUNT_DEACTIVATED = "deactivated"
ACCOUNT_DELETED = "deleted"

# Audit log actions — keep flat string constants so a free-text search
# in DB stays trivial. Anything mutating a user profile must record one.
ACTION_USER_CREATED = "user.created"
ACTION_USER_IMPORTED = "user.imported"
ACTION_USER_UPDATED_IDENTITY = "user.identity_updated"
ACTION_USER_DISPLAY_NAME_RESET = "user.display_name_reset"
ACTION_USER_ROLE_CHANGED = "user.role_changed"
ACTION_USER_PERMISSIONS_CHANGED = "user.permissions_changed"
ACTION_USER_QUOTA_CHANGED = "user.quota_changed"
ACTION_USER_ACCESS_WINDOW = "user.access_window_set"
ACTION_USER_ACCESS_EXTENDED = "user.access_extended"
ACTION_USER_ACCESS_EXPIRED = "user.access_expired"
ACTION_USER_ACTIVATED = "user.activated"
ACTION_USER_DEACTIVATED = "user.deactivated"
ACTION_USER_EMBY_ENABLED = "user.emby_enabled"
ACTION_USER_EMBY_DISABLED = "user.emby_disabled"
ACTION_USER_EMBY_LINK_CHANGED = "user.emby_link_changed"
ACTION_USER_EMBY_ACCESS_CLOSED = "user.emby_access_closed"
ACTION_USER_PASSWORD_RESET = "user.password_reset"  # noqa: S105 -- audit log action identifier, not a credential value
ACTION_USER_NOTES_UPDATED = "user.notes_updated"
ACTION_USER_PLAYS_ERASED = "user.plays_erased"

# Admin debug actions — surgical XP / level / achievement edits.
ACTION_DEBUG_XP_GRANTED = "debug.xp_granted"
ACTION_DEBUG_LEVEL_SET = "debug.level_set"
ACTION_DEBUG_ACHIEVEMENT_UNLOCKED = "debug.achievement_unlocked"
ACTION_DEBUG_ACHIEVEMENT_LOCKED = "debug.achievement_locked"
ACTION_DEBUG_ACHIEVEMENT_RESET_ALL = "debug.achievement_reset_all"
ACTION_DEBUG_ACHIEVEMENT_RECHECK_ALL = "debug.achievement_recheck_all"
ACTION_DEBUG_ZONE_CORRECTION = "debug.zone_correction"
ACTION_DEBUG_ZONE_CORRECTION_PLAYER = "debug.zone_correction_player"
ACTION_DEBUG_WATCH_XP_RECALC = "debug.watch_xp_recalc"
ACTION_DEBUG_WATCH_XP_RECALC_PLAYER = "debug.watch_xp_recalc_player"
ACTION_DEBUG_FULL_RECALC = "debug.full_recalc"
ACTION_DEBUG_FULL_RECALC_PLAYER = "debug.full_recalc_player"
ACTION_DEBUG_FULL_RECALC_UNDONE = "debug.full_recalc_undone"
ACTION_DEBUG_FULL_RECALC_UNDONE_PLAYER = "debug.full_recalc_undone_player"
ACTION_SYSTEM_TIMEZONE_CHANGED = "system.timezone_changed"
ACTION_SYSTEM_COUNTRY_CHANGED = "system.country_changed"
ACTION_SYSTEM_STREAK_PAUSE_ADDED = "system.streak_pause_added"
ACTION_SYSTEM_STREAK_PAUSE_REMOVED = "system.streak_pause_removed"
ACTION_SYSTEM_HISTORY_RELINKED = "system.history_relinked"
ACTION_USER_TAGS_UPDATED = "user.tags_updated"
ACTION_USER_NOTIFICATION_SENT = "user.notification_sent"
ACTION_USER_RGPD_EXPORT = "user.rgpd_export"
ACTION_USER_SOFT_DELETED = "user.soft_deleted"
ACTION_USER_RESTORED = "user.restored"
ACTION_USER_BULK = "user.bulk_action"
ACTION_USER_FORCE_LOGOUT = "user.force_logout"
ACTION_USER_DELETION_REQUEST_CANCELLED = "user.deletion_request_cancelled"
ACTION_ADULT_MARK_CONFIRMED = "adult_mark.confirmed"
ACTION_ADULT_MARK_REJECTED = "adult_mark.rejected"
ACTION_POLL_CREATED = "poll.created"
ACTION_POLL_CORRECTED = "poll.corrected"
ACTION_POLL_CLOSED = "poll.closed"
ACTION_POLL_DELETED = "poll.deleted"
ACTION_POLL_ANSWER_REMOVED = "poll.answer_removed"

# Bulk action ids used by the list view.
BULK_ACTIVATE = "activate"
BULK_DEACTIVATE = "deactivate"
BULK_DELETE = "delete"
BULK_SET_ROLE = "set_role"
BULK_SET_PERMISSIONS = "set_permissions"
BULK_SET_QUOTA = "set_quota"
BULK_EXPORT = "export"
BULK_ACTIONS = (
    BULK_ACTIVATE, BULK_DEACTIVATE, BULK_DELETE,
    BULK_SET_ROLE, BULK_SET_PERMISSIONS, BULK_SET_QUOTA, BULK_EXPORT,
)

# Refusal code for an action an admin may not run on their own account.
ERR_SELF_ACTION_FORBIDDEN = "self_action_forbidden"

# Why the media server no longer lets a member in (``emby_access_check``).
EMBY_USER_BLOCKED = "blocked"
EMBY_USER_REMOVED = "removed"

# Why an account may not be linked to a media-server user (``emby_links``,
# ``admin_users_links``).
ERR_LINK_LOCAL_ACCOUNT = "link_local_account"
ERR_LINK_ERASED_IDENTITY = "link_erased_identity"
ERR_LINK_DELETED_ACCOUNT = "link_deleted_account"
ERR_LINK_HELD = "link_held"
# What a link chosen by an administrator can no longer find.
ERR_NO_EMBY_USERS = "no_source"
ERR_EMBY_USER_NOT_FOUND = "user_not_found"
ERR_PROFILE_NOT_FOUND = "profile_not_found"

# Number of days before access_end_date that should surface a warning
# in the list ("expires soon" filter + visual badge on the row).
ACCESS_EXPIRY_WARNING_DAYS = 7

# A user that hasn't pinged the API for more than this is considered
# offline by the online indicator on the list.
ONLINE_WINDOW_SECONDS = 90

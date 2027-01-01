"""Notification ``type`` slugs written by the portal producers and read by the
bell + the Discord templates, plus the catalogue of what a member may turn off.

Centralised so producers don't hand-write the strings; the Discord lookup
tables in :mod:`services.discord` key off these same string values.

A situation joins the catalogue only once something can emit it: a line the
settings screen offers while nothing triggers it would be a setting that does
nothing. The situations still to be built have their own ticket.
"""
from dataclasses import dataclass
from typing import Final

__all__ = [
    "ANNOUNCED_VERSION_SETTING",
    "ANNOUNCEMENT_MARKS",
    "CROSSING",
    "DUPLICATES_KNOWN_SETTING",
    "FAMILY_ACCOUNT",
    "FAMILY_CHAT",
    "FAMILY_LIBRARY",
    "FAMILY_LISTS",
    "FAMILY_ORDER",
    "FAMILY_PARTIES",
    "FAMILY_PROGRESS",
    "FAMILY_REQUESTS",
    "FAMILY_SERVER",
    "FAMILY_STAFF",
    "FAMILY_TICKETS",
    "FOLLOWED_SERIES_READING_SETTING",
    "HEALTH_BASELINE_SETTING",
    "LEADERBOARD_RECAP_MONTH_SETTING",
    "LEADERBOARD_TOP3_UNTOLD_SETTING",
    "LIBRARY_SEEN_INDEX_SETTING",
    "NOTIF_ACCESS_ENDING",
    "NOTIF_ACCOUNT_EXPIRED",
    "NOTIF_ACHIEVEMENT_UNLOCKED",
    "NOTIF_ADMIN_MESSAGE",
    "NOTIF_AWAITED_FILM",
    "NOTIF_CHAT_MENTION",
    "NOTIF_CHAT_MESSAGE_REPORTED",
    "NOTIF_DISPLAY_NAME_RESET",
    "NOTIF_DUPLICATE_FOUND",
    "NOTIF_EVENT_ACCEPTED",
    "NOTIF_EVENT_CANCELLED",
    "NOTIF_EVENT_DECLINED",
    "NOTIF_EVENT_INVITATION",
    "NOTIF_EVENT_MODIFIED",
    "NOTIF_EVENT_REMOVED",
    "NOTIF_EVENT_ROOM_OPEN",
    "NOTIF_FAVORITE_GENRE_ADDED",
    "NOTIF_FOLLOWED_SERIES",
    "NOTIF_HEALTH_PROBLEM",
    "NOTIF_LEADERBOARD_MONTH",
    "NOTIF_LEADERBOARD_TOP3",
    "NOTIF_LEVEL_UP",
    "NOTIF_LIST_CONTRIBUTOR_ADDED",
    "NOTIF_LIST_COPIED",
    "NOTIF_LIST_ITEM_AVAILABLE",
    "NOTIF_LIST_TITLE_ADDED",
    "NOTIF_MAINTENANCE_STARTED",
    "NOTIF_NEWS_PUBLISHED",
    "NOTIF_NEW_DEVICE",
    "NOTIF_NEW_REQUEST",
    "NOTIF_PASSWORD_CHANGED",
    "NOTIF_POLL_OPENED",
    "NOTIF_POLL_REMINDER",
    "NOTIF_POLL_RESULT",
    "NOTIF_PORTAL_VERSION",
    "NOTIF_REPORT_HANDLED",
    "NOTIF_REQUEST_APPROVED",
    "NOTIF_REQUEST_AVAILABLE",
    "NOTIF_REQUEST_REJECTED",
    "NOTIF_REQUEST_SEASON_AVAILABLE",
    "NOTIF_SIGN_IN_REFUSED",
    "NOTIF_STREAK_AT_RISK",
    "NOTIF_TICKET_ANSWERED",
    "NOTIF_TICKET_CREATED",
    "NOTIF_TICKET_REPLIED",
    "NOTIF_TICKET_RESOLVED",
    "NOTIF_XP_BOOST_STARTED",
    "NOTIF_YEAR_IN_REVIEW",
    "POLL_LINES",
    "SITUATIONS",
    "TICKET_NEWS_WINDOW_SECONDS",
    "YEAR_IN_REVIEW_TOLD_SETTING",
    "Situation",
]

NOTIF_EVENT_INVITATION: Final[str] = "event_invitation"
NOTIF_EVENT_ACCEPTED: Final[str] = "event_accepted"
NOTIF_EVENT_DECLINED: Final[str] = "event_declined"
NOTIF_EVENT_MODIFIED: Final[str] = "event_modified"
NOTIF_EVENT_CANCELLED: Final[str] = "event_cancelled"
NOTIF_EVENT_REMOVED: Final[str] = "event_removed"
NOTIF_EVENT_ROOM_OPEN: Final[str] = "event_room_open"
NOTIF_REQUEST_APPROVED: Final[str] = "request_approved"
NOTIF_REQUEST_AVAILABLE: Final[str] = "request_available"
NOTIF_REQUEST_REJECTED: Final[str] = "request_rejected"
NOTIF_TICKET_CREATED: Final[str] = "ticket_created"
NOTIF_TICKET_ANSWERED: Final[str] = "ticket_answered"
NOTIF_TICKET_REPLIED: Final[str] = "ticket_replied"
NOTIF_TICKET_RESOLVED: Final[str] = "ticket_resolved"
NOTIF_CHAT_MESSAGE_REPORTED: Final[str] = "chat_message_reported"
NOTIF_ADMIN_MESSAGE: Final[str] = "admin_message"
NOTIF_LIST_COPIED: Final[str] = "list_copied"
NOTIF_LIST_CONTRIBUTOR_ADDED: Final[str] = "list_contributor_added"
NOTIF_LIST_TITLE_ADDED: Final[str] = "list_title_added"
NOTIF_ACHIEVEMENT_UNLOCKED: Final[str] = "achievement_unlocked"
NOTIF_LEVEL_UP: Final[str] = "level_up"
NOTIF_XP_BOOST_STARTED: Final[str] = "xp_boost_started"
NOTIF_LEADERBOARD_TOP3: Final[str] = "leaderboard_top3"
NOTIF_LEADERBOARD_MONTH: Final[str] = "leaderboard_month"
NOTIF_STREAK_AT_RISK: Final[str] = "streak_at_risk"
NOTIF_YEAR_IN_REVIEW: Final[str] = "year_in_review"
NOTIF_REQUEST_SEASON_AVAILABLE: Final[str] = "request_season_available"
NOTIF_LIST_ITEM_AVAILABLE: Final[str] = "list_item_available"
NOTIF_FAVORITE_GENRE_ADDED: Final[str] = "favorite_genre_added"
NOTIF_FOLLOWED_SERIES: Final[str] = "followed_series_episodes"
# It came out, then it is in the library: one choice for both.
NOTIF_AWAITED_FILM: Final[str] = "awaited_film"
NOTIF_NEW_DEVICE: Final[str] = "new_device_sign_in"
NOTIF_SIGN_IN_REFUSED: Final[str] = "sign_in_refused"
NOTIF_PASSWORD_CHANGED: Final[str] = "password_changed"  # noqa: S105 -- notification slug, not a credential value
NOTIF_DISPLAY_NAME_RESET: Final[str] = "display_name_reset"
NOTIF_ACCESS_ENDING: Final[str] = "access_ending"
NOTIF_MAINTENANCE_STARTED: Final[str] = "maintenance_started"
NOTIF_NEWS_PUBLISHED: Final[str] = "news_published"
NOTIF_PORTAL_VERSION: Final[str] = "portal_version_released"
# It opens, then the reminders to answer it: one line of the bell for both, the last told.
NOTIF_POLL_OPENED: Final[str] = "poll_opened"
NOTIF_POLL_REMINDER: Final[str] = "poll_reminder"
NOTIF_POLL_RESULT: Final[str] = "poll_result"
POLL_LINES: Final[tuple[str, ...]] = (NOTIF_POLL_OPENED, NOTIF_POLL_REMINDER)
NOTIF_CHAT_MENTION: Final[str] = "chat_mention"
NOTIF_REPORT_HANDLED: Final[str] = "report_handled"
NOTIF_NEW_REQUEST: Final[str] = "new_request"
NOTIF_DUPLICATE_FOUND: Final[str] = "duplicate_found"
NOTIF_HEALTH_PROBLEM: Final[str] = "health_problem"
NOTIF_ACCOUNT_EXPIRED: Final[str] = "account_expired"

# An answer to a ticket and its being settled this close together make one notification,
# the second, and a ticket reopened by then was never settled. So both wait that long
# before they go to a phone.
TICKET_NEWS_WINDOW_SECONDS: Final[int] = 60

# The month a recap last went out for, as ``YYYY-MM``. Empty on an instance
# that never sent one: the first pass takes the month then closing as done, so
# nobody is handed a recap of a month they were never ranked in.
LEADERBOARD_RECAP_MONTH_SETTING: Final[str] = "portal.leaderboard.recap_month"

# The last year the members were told they can look back on. Empty on an instance that never
# told one: the first pass takes the year that has ended as told.
YEAR_IN_REVIEW_TOLD_SETTING: Final[str] = "portal.year_in_review.told"

# How far the library sweep has already told the members about, as the index
# row of the last title it looked at. Empty on an instance that never swept:
# the first pass sets the mark and says nothing, so a fresh install does not
# pour its whole library into every bell.
LIBRARY_SEEN_INDEX_SETTING: Final[str] = "portal.library.seen_index_id"

# When each library was last read, as of the last time new episodes were told: a JSON object,
# by library. Empty until a first reading was looked at.
FOLLOWED_SERIES_READING_SETTING: Final[str] = "portal.library.followed_readings"

# The last portal version the members were told about. A migration sets it on an
# instance that already had accounts; empty, the instance is new, and the version
# it starts on is news to nobody.
ANNOUNCED_VERSION_SETTING: Final[str] = "portal.announced_version"

# The duplicates the last scan held, as a JSON list of their groups. Empty until
# a scan ran: what it finds first was there before anybody was told of anything.
DUPLICATES_KNOWN_SETTING: Final[str] = "duplicates.known_groups"

# Whether the stored health results come from a scan that read the whole library,
# "true" or not: only those can tell a new problem from one it had missed.
HEALTH_BASELINE_SETTING: Final[str] = "healthcheck.last_scan_complete"

# Whom a recalculation of everybody's XP brought into the top three of the month: nobody is told of it.
# JSON, « {"month": "2026-06", "members": [12]} ».
LEADERBOARD_TOP3_UNTOLD_SETTING: Final[str] = "portal.leaderboard.top3_untold"

# Every setting above: how far the members were told, not how the instance is set
# up. Restoring a backup leaves them alone, or it would all be told again.
ANNOUNCEMENT_MARKS: Final[frozenset[str]] = frozenset({
    LEADERBOARD_RECAP_MONTH_SETTING,
    LEADERBOARD_TOP3_UNTOLD_SETTING,
    YEAR_IN_REVIEW_TOLD_SETTING,
    LIBRARY_SEEN_INDEX_SETTING,
    FOLLOWED_SERIES_READING_SETTING,
    ANNOUNCED_VERSION_SETTING,
    DUPLICATES_KNOWN_SETTING,
    HEALTH_BASELINE_SETTING,
})

# How the settings screen groups its lines, in the order it shows them. Each
# family and each situation has its name in the locales (portal.notificationChoices).
FAMILY_REQUESTS: Final[str] = "requests"
FAMILY_TICKETS: Final[str] = "tickets"
FAMILY_PARTIES: Final[str] = "parties"
FAMILY_PROGRESS: Final[str] = "progress"
FAMILY_LISTS: Final[str] = "lists"
FAMILY_CHAT: Final[str] = "chat"
FAMILY_LIBRARY: Final[str] = "library"
FAMILY_ACCOUNT: Final[str] = "account"
FAMILY_SERVER: Final[str] = "server"
FAMILY_STAFF: Final[str] = "staff"

FAMILY_ORDER: Final[tuple[str, ...]] = (
    FAMILY_REQUESTS,
    FAMILY_TICKETS,
    FAMILY_PARTIES,
    FAMILY_LISTS,
    FAMILY_CHAT,
    FAMILY_LIBRARY,
    FAMILY_PROGRESS,
    FAMILY_ACCOUNT,
    FAMILY_SERVER,
    FAMILY_STAFF,
)


@dataclass(frozen=True, slots=True)
class Situation:
    """One line of the settings screen: where it sits and how it starts off.

    A ``mandatory`` line is shown locked and the server never lets it off. A
    ``staff_only`` line is listed for an administrator or a moderator alone,
    an ``admin_only`` one for an administrator, a ``backoffice_only`` one for an
    administrator let into the backoffice: nobody else ever receives it.

    A ``crosses`` one cannot wait: it goes to the phones at once, through the quiet
    hours and past the daily summary.
    """

    family: str
    default_on: bool = True
    mandatory: bool = False
    staff_only: bool = False
    admin_only: bool = False
    backoffice_only: bool = False
    crosses: bool = False


# Every situation a member can be told about today, in the order they read.
# NOTIF_EVENT_MODIFIED has no line until a screen lets somebody edit an event, nor has
# NOTIF_LIST_CONTRIBUTOR_ADDED until one lets them add a person to a list.
SITUATIONS: Final[dict[str, Situation]] = {
    NOTIF_REQUEST_APPROVED: Situation(FAMILY_REQUESTS),
    NOTIF_REQUEST_AVAILABLE: Situation(FAMILY_REQUESTS),
    NOTIF_REQUEST_SEASON_AVAILABLE: Situation(FAMILY_REQUESTS),
    NOTIF_REQUEST_REJECTED: Situation(FAMILY_REQUESTS),
    NOTIF_TICKET_REPLIED: Situation(FAMILY_TICKETS),
    NOTIF_TICKET_RESOLVED: Situation(FAMILY_TICKETS),
    NOTIF_REPORT_HANDLED: Situation(FAMILY_TICKETS),
    NOTIF_EVENT_INVITATION: Situation(FAMILY_PARTIES),
    NOTIF_EVENT_ACCEPTED: Situation(FAMILY_PARTIES),
    NOTIF_EVENT_DECLINED: Situation(FAMILY_PARTIES),
    NOTIF_EVENT_CANCELLED: Situation(FAMILY_PARTIES),
    NOTIF_EVENT_REMOVED: Situation(FAMILY_PARTIES),
    # The start is a quarter of an hour away, and they said yes to it.
    NOTIF_EVENT_ROOM_OPEN: Situation(FAMILY_PARTIES, crosses=True),
    NOTIF_LIST_COPIED: Situation(FAMILY_LISTS),
    NOTIF_LIST_TITLE_ADDED: Situation(FAMILY_LISTS),
    NOTIF_CHAT_MENTION: Situation(FAMILY_CHAT),
    NOTIF_ACHIEVEMENT_UNLOCKED: Situation(FAMILY_PROGRESS),
    NOTIF_LEVEL_UP: Situation(FAMILY_PROGRESS),
    NOTIF_XP_BOOST_STARTED: Situation(FAMILY_PROGRESS),
    NOTIF_LEADERBOARD_TOP3: Situation(FAMILY_PROGRESS),
    NOTIF_LEADERBOARD_MONTH: Situation(FAMILY_PROGRESS),
    NOTIF_YEAR_IN_REVIEW: Situation(FAMILY_PROGRESS),
    # Off by default: a run of days is a game, not everybody's.
    NOTIF_STREAK_AT_RISK: Situation(FAMILY_PROGRESS, default_on=False),
    NOTIF_FOLLOWED_SERIES: Situation(FAMILY_LIBRARY),
    NOTIF_AWAITED_FILM: Situation(FAMILY_LIBRARY),
    NOTIF_LIST_ITEM_AVAILABLE: Situation(FAMILY_LIBRARY),
    # Off by default: a genre matches far more titles than a list does, so the
    # member opts in to hearing about the library filling up.
    NOTIF_FAVORITE_GENRE_ADDED: Situation(FAMILY_LIBRARY, default_on=False),
    # Mandatory: what someone else may be doing to an account, or its end, is
    # nothing its owner should be able to miss.
    NOTIF_NEW_DEVICE: Situation(FAMILY_ACCOUNT, mandatory=True, crosses=True),
    NOTIF_SIGN_IN_REFUSED: Situation(FAMILY_ACCOUNT, mandatory=True, crosses=True),
    NOTIF_PASSWORD_CHANGED: Situation(FAMILY_ACCOUNT, mandatory=True, crosses=True),
    NOTIF_DISPLAY_NAME_RESET: Situation(FAMILY_ACCOUNT, mandatory=True, crosses=True),
    NOTIF_ACCESS_ENDING: Situation(FAMILY_ACCOUNT, mandatory=True),
    NOTIF_MAINTENANCE_STARTED: Situation(FAMILY_SERVER, mandatory=True, crosses=True),
    NOTIF_NEWS_PUBLISHED: Situation(FAMILY_SERVER, mandatory=True),
    NOTIF_POLL_OPENED: Situation(FAMILY_SERVER, mandatory=True),
    NOTIF_POLL_REMINDER: Situation(FAMILY_SERVER),
    NOTIF_POLL_RESULT: Situation(FAMILY_SERVER),
    NOTIF_PORTAL_VERSION: Situation(FAMILY_SERVER),
    NOTIF_ADMIN_MESSAGE: Situation(FAMILY_SERVER, mandatory=True),
    NOTIF_NEW_REQUEST: Situation(FAMILY_STAFF, admin_only=True),
    NOTIF_TICKET_CREATED: Situation(FAMILY_STAFF, admin_only=True),
    NOTIF_TICKET_ANSWERED: Situation(FAMILY_STAFF, admin_only=True),
    NOTIF_CHAT_MESSAGE_REPORTED: Situation(FAMILY_STAFF, staff_only=True),
    NOTIF_DUPLICATE_FOUND: Situation(FAMILY_STAFF, backoffice_only=True),
    NOTIF_HEALTH_PROBLEM: Situation(FAMILY_STAFF, backoffice_only=True),
    NOTIF_ACCOUNT_EXPIRED: Situation(FAMILY_STAFF, backoffice_only=True),
}

CROSSING: Final[frozenset[str]] = frozenset(
    kind for kind, situation in SITUATIONS.items() if situation.crosses
)

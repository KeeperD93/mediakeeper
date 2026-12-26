"""Which bell notifications a push follows, the page each opens, and until when it
still means something."""
from typing import Final

from constants.notifications import (
    NOTIF_ACCESS_ENDING,
    NOTIF_ACHIEVEMENT_UNLOCKED,
    NOTIF_ADMIN_MESSAGE,
    NOTIF_AWAITED_FILM,
    NOTIF_CHAT_MENTION,
    NOTIF_CHAT_MESSAGE_REPORTED,
    NOTIF_DISPLAY_NAME_RESET,
    NOTIF_EVENT_ACCEPTED,
    NOTIF_EVENT_CANCELLED,
    NOTIF_EVENT_DECLINED,
    NOTIF_EVENT_INVITATION,
    NOTIF_EVENT_MODIFIED,
    NOTIF_EVENT_REMOVED,
    NOTIF_EVENT_ROOM_OPEN,
    NOTIF_FAVORITE_GENRE_ADDED,
    NOTIF_FOLLOWED_SERIES,
    NOTIF_HEALTH_PROBLEM,
    NOTIF_LEADERBOARD_MONTH,
    NOTIF_LEADERBOARD_TOP3,
    NOTIF_LEVEL_UP,
    NOTIF_LIST_CONTRIBUTOR_ADDED,
    NOTIF_LIST_ITEM_AVAILABLE,
    NOTIF_LIST_TITLE_ADDED,
    NOTIF_MAINTENANCE_STARTED,
    NOTIF_NEW_DEVICE,
    NOTIF_NEW_REQUEST,
    NOTIF_NEWS_PUBLISHED,
    NOTIF_PASSWORD_CHANGED,
    NOTIF_POLL_OPENED,
    NOTIF_POLL_REMINDER,
    NOTIF_POLL_RESULT,
    NOTIF_PORTAL_VERSION,
    NOTIF_REPORT_HANDLED,
    NOTIF_REQUEST_APPROVED,
    NOTIF_REQUEST_AVAILABLE,
    NOTIF_REQUEST_REJECTED,
    NOTIF_REQUEST_SEASON_AVAILABLE,
    NOTIF_SIGN_IN_REFUSED,
    NOTIF_STREAK_AT_RISK,
    NOTIF_TICKET_ANSWERED,
    NOTIF_TICKET_CREATED,
    NOTIF_TICKET_REPLIED,
    NOTIF_TICKET_RESOLVED,
    NOTIF_XP_BOOST_STARTED,
    NOTIF_YEAR_IN_REVIEW,
)
from services.portal.push._wordings import OTHERWISE

_MEDIA_PAGE: Final[str] = "/portal/media/{media_type}/{tmdb_id}"
_TICKET_PAGE: Final[str] = "/portal/tickets/{ticket_id}"
_EVENT_WINDOW: Final[str] = "/portal?open=event&event={event_id}"
_ACCOUNT_TAB: Final[str] = "/portal/settings#account"
_DIGEST: Final[str] = "/portal?open=digest"
_POLL: Final[str] = "/portal?open=digest&digest={poll_id}"
# Read in full in the bell, and nowhere else.
BELL_PAGE: Final[str] = "/portal?open=notifications"

# The bell types a push follows, each with the page it opens. A type missing here
# stays on the bell.
DESTINATIONS: Final[dict[str, str]] = {
    NOTIF_REQUEST_APPROVED: _MEDIA_PAGE,
    NOTIF_REQUEST_AVAILABLE: _MEDIA_PAGE,
    NOTIF_REQUEST_SEASON_AVAILABLE: _MEDIA_PAGE,
    NOTIF_REQUEST_REJECTED: _MEDIA_PAGE,
    NOTIF_TICKET_REPLIED: _TICKET_PAGE,
    NOTIF_TICKET_RESOLVED: _TICKET_PAGE,
    NOTIF_TICKET_CREATED: _TICKET_PAGE,
    NOTIF_TICKET_ANSWERED: _TICKET_PAGE,
    NOTIF_EVENT_INVITATION: _EVENT_WINDOW,
    NOTIF_EVENT_ACCEPTED: _EVENT_WINDOW,
    NOTIF_EVENT_DECLINED: _EVENT_WINDOW,
    NOTIF_EVENT_MODIFIED: _EVENT_WINDOW,
    NOTIF_EVENT_CANCELLED: _EVENT_WINDOW,
    # A private event no longer opens for whoever was taken off it.
    NOTIF_EVENT_REMOVED: "/portal",
    NOTIF_EVENT_ROOM_OPEN: "/portal/rooms/{event_id}",
    NOTIF_LIST_CONTRIBUTOR_ADDED: "/portal/lists",
    NOTIF_LIST_TITLE_ADDED: "/portal/lists",
    NOTIF_LIST_ITEM_AVAILABLE: _MEDIA_PAGE,
    NOTIF_LIST_ITEM_AVAILABLE + OTHERWISE: "/portal/lists",
    NOTIF_FAVORITE_GENRE_ADDED: "/portal/category/recently-added",
    NOTIF_FOLLOWED_SERIES: _MEDIA_PAGE,
    NOTIF_AWAITED_FILM: _MEDIA_PAGE,
    NOTIF_ACHIEVEMENT_UNLOCKED: "/portal/me",
    NOTIF_LEVEL_UP: "/portal/me",
    NOTIF_XP_BOOST_STARTED: "/portal",
    NOTIF_LEADERBOARD_TOP3: "/portal/leaderboard",
    NOTIF_LEADERBOARD_MONTH: "/portal/leaderboard",
    NOTIF_YEAR_IN_REVIEW: "/portal/wrapped?year={year}",
    NOTIF_STREAK_AT_RISK: "/portal/me",
    NOTIF_NEW_DEVICE: _ACCOUNT_TAB,
    NOTIF_SIGN_IN_REFUSED: _ACCOUNT_TAB,
    NOTIF_PASSWORD_CHANGED: _ACCOUNT_TAB,
    NOTIF_DISPLAY_NAME_RESET: "/portal/settings#identity",
    NOTIF_ACCESS_ENDING: _ACCOUNT_TAB,
    NOTIF_MAINTENANCE_STARTED: "/portal",
    NOTIF_NEWS_PUBLISHED: _DIGEST,
    NOTIF_POLL_OPENED: _POLL,
    NOTIF_POLL_REMINDER: _POLL,
    NOTIF_POLL_RESULT: _POLL,
    NOTIF_PORTAL_VERSION: "/portal/changelog",
    NOTIF_ADMIN_MESSAGE: BELL_PAGE,
    NOTIF_CHAT_MENTION: "/portal?open=chat",
    NOTIF_CHAT_MESSAGE_REPORTED: BELL_PAGE,
    NOTIF_REPORT_HANDLED: "/portal",
    NOTIF_NEW_REQUEST: "/portal/requests",
    NOTIF_HEALTH_PROBLEM: "/health",
}

# The types that mean nothing long after they were sent, in seconds: a maintenance
# is over by then, or its members have seen it for themselves.
LASTS: Final[dict[str, int]] = {NOTIF_MAINTENANCE_STARTED: 2 * 3600}

# The types that mean nothing past a moment, each with the field of the bell
# payload that holds that moment.
EXPIRES_AT: Final[dict[str, str]] = {
    NOTIF_EVENT_INVITATION: "scheduled_at",
    NOTIF_EVENT_MODIFIED: "scheduled_at",
    NOTIF_EVENT_ROOM_OPEN: "scheduled_at",
    NOTIF_XP_BOOST_STARTED: "ends_at",
    NOTIF_STREAK_AT_RISK: "until",
    NOTIF_ACCESS_ENDING: "ends_at",
    NOTIF_POLL_OPENED: "ends_at",
    NOTIF_POLL_REMINDER: "ends_at",
}

# The types taken back, or replaced by another, within moments, hence sent once that
# time is over: a phone cannot be asked for a message back.
HELD_BACK: Final[frozenset[str]] = frozenset({NOTIF_TICKET_REPLIED, NOTIF_TICKET_RESOLVED})

/**
 * In-app notification type strings. Must match the `type` column emitted
 * by the backend portal notification service (`backend/services/portal/
 * notifications.py` and its callers). Used by the notification bell to
 * pick icons / navigation targets.
 */
export const NOTIF_TYPE = Object.freeze({
  REQUEST_APPROVED: 'request_approved',
  REQUEST_AVAILABLE: 'request_available',
  REQUEST_REJECTED: 'request_rejected',
  REQUEST_SEASON_AVAILABLE: 'request_season_available',
  PARTIALLY_AVAILABLE: 'partially_available',
  NEW_REQUEST: 'new_request',
  TICKET_CREATED: 'ticket_created',
  TICKET_ANSWERED: 'ticket_answered',
  TICKET_REPLIED: 'ticket_replied',
  TICKET_RESOLVED: 'ticket_resolved',
  EVENT_ROOM_OPEN: 'event_room_open',
  CHAT_MESSAGE_REPORTED: 'chat_message_reported',
  ADMIN_MESSAGE: 'admin_message',
  LIST_COPIED: 'list_copied',
  LIST_CONTRIBUTOR_ADDED: 'list_contributor_added',
  LIST_TITLE_ADDED: 'list_title_added',
  LIST_ITEM_AVAILABLE: 'list_item_available',
  FAVORITE_GENRE_ADDED: 'favorite_genre_added',
  FOLLOWED_SERIES: 'followed_series_episodes',
  AWAITED_FILM: 'awaited_film',
  ACHIEVEMENT_UNLOCKED: 'achievement_unlocked',
  LEVEL_UP: 'level_up',
  XP_BOOST_STARTED: 'xp_boost_started',
  LEADERBOARD_TOP3: 'leaderboard_top3',
  LEADERBOARD_MONTH: 'leaderboard_month',
  YEAR_IN_REVIEW: 'year_in_review',
  STREAK_AT_RISK: 'streak_at_risk',
  NEW_DEVICE: 'new_device_sign_in',
  SIGN_IN_REFUSED: 'sign_in_refused',
  PASSWORD_CHANGED: 'password_changed',
  DISPLAY_NAME_RESET: 'display_name_reset',
  ACCESS_ENDING: 'access_ending',
  MAINTENANCE_STARTED: 'maintenance_started',
  NEWS_PUBLISHED: 'news_published',
  PORTAL_VERSION: 'portal_version_released',
  POLL_OPENED: 'poll_opened',
  POLL_REMINDER: 'poll_reminder',
  POLL_RESULT: 'poll_result',
  CHAT_MENTION: 'chat_mention',
  REPORT_HANDLED: 'report_handled',
  DUPLICATE_FOUND: 'duplicate_found',
  HEALTH_PROBLEM: 'health_problem',
  ACCOUNT_EXPIRED: 'account_expired',
} as const)

export type NotifType = (typeof NOTIF_TYPE)[keyof typeof NOTIF_TYPE]

/** The lines that ask to answer a poll, taken back once it is. */
export const POLL_LINES: readonly string[] = Object.freeze([
  NOTIF_TYPE.POLL_OPENED,
  NOTIF_TYPE.POLL_REMINDER,
])

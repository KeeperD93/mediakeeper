// The notification choices as the server lists them to an administrator let into the
// backoffice: every family and every line there is, with their defaults.

import { jsonResponse } from './api-mocks.js'

const line = (kind, enabled = true, mandatory = false) => ({ kind, enabled, mandatory })
const lines = (...kinds) => kinds.map(kind => line(kind))
const locked = (...kinds) => kinds.map(kind => line(kind, true, true))

export const NOTIFICATION_FAMILIES = [
  {
    key: 'requests',
    situations: lines(
      'request_approved',
      'request_available',
      'request_season_available',
      'request_rejected',
    ),
  },
  { key: 'tickets', situations: lines('ticket_replied', 'ticket_resolved', 'report_handled') },
  {
    key: 'parties',
    situations: lines(
      'event_invitation',
      'event_accepted',
      'event_declined',
      'event_cancelled',
      'event_removed',
      'event_room_open',
    ),
  },
  { key: 'lists', situations: lines('list_copied', 'list_contributor_added') },
  { key: 'chat', situations: lines('chat_mention') },
  {
    key: 'library',
    situations: [line('list_item_available'), line('favorite_genre_added', false)],
  },
  {
    key: 'progress',
    situations: [
      ...lines(
        'achievement_unlocked',
        'level_up',
        'xp_boost_started',
        'leaderboard_top3',
        'leaderboard_month',
      ),
      line('streak_at_risk', false),
    ],
  },
  {
    key: 'account',
    situations: locked(
      'new_device_sign_in',
      'sign_in_refused',
      'password_changed',
      'display_name_reset',
      'access_ending',
    ),
  },
  {
    key: 'server',
    situations: [
      ...locked('maintenance_started', 'news_published', 'poll_opened'),
      ...lines('poll_reminder', 'poll_result', 'portal_version_released'),
      ...locked('admin_message'),
    ],
  },
  {
    key: 'staff',
    situations: lines(
      'new_request',
      'ticket_created',
      'ticket_answered',
      'chat_message_reported',
      'duplicate_found',
      'health_problem',
      'account_expired',
    ),
  },
]

/** The hours of a member who never set any. */
export const NOTIFICATION_TIMING = {
  quiet_enabled: false,
  quiet_from: '23:00',
  quiet_until: '07:00',
  summary_enabled: false,
  summary_at: '09:00',
  timezone: 'Europe/Paris',
}

const on = (pathname, body) => ({
  name: pathname,
  match: url => url.pathname === pathname,
  handler: jsonResponse(body),
})

/** The choices, and an instance that can send, with no device of the viewer's yet. */
export const notificationHandlers = () => [
  on('/api/portal/notification-settings', { families: NOTIFICATION_FAMILIES }),
  on('/api/portal/notification-settings/timing', NOTIFICATION_TIMING),
  on('/api/portal/push/key', { key: 'test-key', ready: true, mark: 'test-mark' }),
  on('/api/portal/push/devices', { devices: [] }),
]

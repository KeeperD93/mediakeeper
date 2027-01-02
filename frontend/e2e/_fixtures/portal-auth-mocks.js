// Authenticated Portal mock layer — composes on top of api-mocks.js.
//
// Goal: drive Portal-only Playwright smoke tests without booting a real
// backend, a real session, or a real account. Every handler in this file
// returns a deterministic, fully-fictional payload so the page renders
// the "logged-in viewer with nothing to show" baseline (empty lists,
// empty news, empty tickets, etc.).
//
// No secrets, no real users, no third-party hosts.

import { readFileSync } from 'node:fs'
import { mockApi, jsonResponse } from './api-mocks.js'

// What the server answers to a sign-in, field for field: a server test keeps the files in
// step with the real answers.
const answerIn = file => JSON.parse(readFileSync(new URL(file, import.meta.url), 'utf8'))
const SIGNED_IN = answerIn('./signed-in-member.json')

/** The answer to an administrator's, which also does for the backoffice's /auth/me. */
export const ADMIN_SIGN_IN_ANSWER = Object.freeze(answerIn('./signed-in-admin.json'))

// Fictional viewer used by every authenticated smoke test, its first-login wizard done.
// Override individual fields via ``mockAuthenticatedPortal({ profile: { ... } })``
// when a test needs a different role/locale/feature flag.
export const DEFAULT_VIEWER_PROFILE = Object.freeze(SIGNED_IN.profile)

/** The server's answer to the sign-in of this member. */
export const signInAnswer = (profile = DEFAULT_VIEWER_PROFILE) => ({
  ...SIGNED_IN,
  username: profile.display_name.toLowerCase(),
  profile,
})

// Fictional portal admin, for the admin-only pages (requests queue).
export const ADMIN_VIEWER_PROFILE = Object.freeze({
  ...DEFAULT_VIEWER_PROFILE,
  display_name: 'E2E Admin',
  role: 'admin',
})

const DEFAULT_GDPR = Object.freeze({
  enabled: false,
  deletion_requested_at: null,
  pending_deletion_at: null,
})

const DEFAULT_UI = Object.freeze({ show_requests_tab: false, hero_trend_count: 10 })

function pathHandler(name, pathname, body, status = 200) {
  return {
    name,
    match: url => url.pathname === pathname,
    handler: jsonResponse(body, status),
  }
}

/**
 * Handlers covering every /api/portal call PortalLayout fires at boot:
 * /auth/me, /daily-digest, /events/rooms, /maintenance, /notifications/count.
 *
 * The chat websocket is NOT mocked — ``chat_enabled: false`` short-circuits
 * ``initGlobalChat`` before any /api/portal/chat call is made.
 */
export function portalLayoutHandlers({
  profile = DEFAULT_VIEWER_PROFILE,
  unreadNewsCount = 0,
  ui = DEFAULT_UI,
  gdpr = DEFAULT_GDPR,
} = {}) {
  return [
    pathHandler('portal-auth-me-authenticated', '/api/portal/auth/me', {
      // The portal speaks the viewer's own language, else the instance's, as on the server.
      profile: { ...profile, effective_language: profile.language ?? profile.instance_language },
      unread_news_count: unreadNewsCount,
      ui: { ...ui },
      gdpr: { ...gdpr },
    }),
    pathHandler('portal-daily-digest', '/api/portal/daily-digest', {
      dismissed: true,
      digest: null,
    }),
    // What the window of the digest says of its news: nothing waits for the answer.
    {
      name: 'portal-news-noted',
      match: url => /^\/api\/portal\/news\/(?:read\/\d+|\d+\/(?:seen|opened))$/.test(url.pathname),
      handler: jsonResponse({ success: true }),
    },
    pathHandler('portal-events-rooms', '/api/portal/events/rooms', { items: [] }),
    pathHandler('portal-maintenance', '/api/portal/maintenance', { enabled: false, text: '' }),
    pathHandler('portal-notifications-count', '/api/portal/notifications/count', { unread: 0 }),
  ]
}

/** Handlers for /portal/lists (both "Mine" and "Public" tabs). */
export function portalListsHandlers() {
  return [
    pathHandler('portal-lists-mine', '/api/portal/lists', { items: [] }),
    pathHandler('portal-lists-public', '/api/portal/lists/public', { items: [] }),
  ]
}

/** Handlers for /portal/settings (every tab — appearance, identity, ...). */
export function portalSettingsHandlers({ profile = DEFAULT_VIEWER_PROFILE } = {}) {
  return [
    pathHandler('portal-username-state', '/api/portal/profiles/me/username-state', {
      must_set: false,
      locked: false,
      locked_until: null,
      lock_days: 180,
      current: profile.display_name,
    }),
    pathHandler('portal-titles', '/api/portal/profiles/me/titles', {
      titles: [],
      catalogue: [],
    }),
    pathHandler('portal-avatar-effects', '/api/portal/profiles/me/avatar-effects', {
      effects: [],
    }),
    // Profile core + lists wave — empty payloads keep the hero in its
    // "no data yet" state without spawning availability batch calls.
    pathHandler('portal-catalog-profile-full', '/api/portal/catalog/profile-full', null),
    pathHandler('portal-achievements-me', '/api/portal/achievements/me', null),
    pathHandler(
      'portal-catalog-recommendations-full',
      '/api/portal/catalog/recommendations-full',
      null,
    ),
    pathHandler('portal-library-continue', '/api/portal/library/continue', null),
    pathHandler(
      'portal-catalog-recommended-for-me',
      '/api/portal/catalog/recommended-for-me',
      null,
    ),
    // Same pathname for both ?media_type=tv and ?media_type=movie.
    pathHandler(
      'portal-catalog-because-you-watched',
      '/api/portal/catalog/because-you-watched',
      null,
    ),
    pathHandler('portal-catalog-preferences-based', '/api/portal/catalog/preferences-based', null),
  ]
}

/** Handlers for /portal/tickets. */
export function portalTicketsHandlers() {
  return [
    pathHandler('portal-tickets', '/api/portal/tickets', {
      items: [],
      next_cursor: null,
      has_more: false,
    }),
  ]
}

/** Handlers for the admin requests queue (/portal/requests), empty. */
export function portalRequestsQueueHandlers() {
  return [
    pathHandler('portal-requests-admin', '/api/portal/requests/admin', {
      items: [],
      total: 0,
      page: 1,
      per_page: 25,
    }),
    pathHandler('portal-admin-stats', '/api/portal/admin/stats', {
      pending_requests: 0,
      total_requests: 0,
      approved_this_week: 0,
      approved_total: 0,
      rejected_this_week: 0,
      rejected_total: 0,
      available_count: 0,
      available_total: 0,
    }),
  ]
}

const EMPTY_LEADERBOARD = Object.freeze({
  items: [],
  viewer_rank: null,
  viewer_entry: null,
  stats: {
    period_label: '',
    total_players: 0,
    total_xp: 0,
    total_trophies: 0,
    days_remaining: 0,
    days_in_month: 30,
    my_xp: null,
    my_delta_week: null,
    projected_end_rank: null,
  },
})

export const LEADERBOARD_ROUTE = '/api/portal/achievements/leaderboard/activity'

/** Handlers for the dedicated /portal/leaderboard page, empty by default. */
export function portalLeaderboardHandlers(body = EMPTY_LEADERBOARD) {
  return [pathHandler('portal-leaderboard-activity', LEADERBOARD_ROUTE, body)]
}

/**
 * Install the authenticated-Portal mock layer on a Playwright page.
 *
 * @param {import('@playwright/test').Page} page
 * @param {object} [options]
 * @param {object} [options.profile] — override individual viewer fields.
 * @param {number} [options.unreadNewsCount]
 * @param {object} [options.ui]
 * @param {object} [options.gdpr]
 * @param {Array} [options.pageHandlers] — page-specific handlers
 *   (call ``portalListsHandlers()``, ``portalSettingsHandlers()``,
 *   ``portalTicketsHandlers()`` and spread the results here).
 * @param {Array} [options.extraOverrides] — free-form route overrides
 *   evaluated before everything else.
 * @returns {Promise<{unexpected: Array<{method: string, url: string}>}>}
 */
export async function mockAuthenticatedPortal(page, options = {}) {
  const {
    profile = DEFAULT_VIEWER_PROFILE,
    unreadNewsCount = 0,
    ui = DEFAULT_UI,
    gdpr = DEFAULT_GDPR,
    pageHandlers = [],
    extraOverrides = [],
  } = options

  const overrides = [
    ...extraOverrides,
    ...pageHandlers,
    ...portalLayoutHandlers({ profile, unreadNewsCount, ui, gdpr }),
  ]
  return mockApi(page, { overrides })
}

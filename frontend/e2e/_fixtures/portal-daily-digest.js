// « What's new today? » opening by itself over a portal page, with fictional content in
// every section.

import { expect } from '@playwright/test'
import { jsonResponse } from './api-mocks.js'
import {
  DEFAULT_VIEWER_PROFILE,
  mockAuthenticatedPortal,
  portalListsHandlers,
} from './portal-auth-mocks.js'

const hoursAgo = hours => new Date(Date.now() - hours * 3600e3).toISOString()

const entry = (rank, name, extra = {}) => ({
  rank,
  user_id: 1000 + rank,
  display_name: name,
  avatar_url: null,
  avatar_effect: null,
  level: 20 + rank,
  tier: 'platinum',
  title_key: 'passionate',
  period_xp: 1300 - rank * 100,
  movement: 0,
  trophies_won: 0,
  is_current_user: false,
  ...extra,
})

const news = (id, extra) => ({
  id,
  title: `Test news ${id}`,
  content: '<p>First paragraph.</p><p>Second paragraph.</p>',
  image_url: null,
  type: 'announcement',
  pinned: false,
  created_at: '2026-11-12T10:00:00Z',
  is_new: false,
  ...extra,
})

export const DIGEST = {
  date: '2026-11-13',
  empty: false,
  me: { display_name: 'Alice', avatar_url: null, avatar_effect: 'community', tier: 'gold' },
  level: {
    level: 12,
    xp: 340,
    xp_current_level: 300,
    xp_next_level: 500,
    xp_into_level: 40,
    percent: 68,
    maxed: false,
    title_key: 'regular',
    tier: 'gold',
    xp_yesterday: 45,
  },
  expiry: { ends_at: '2026-12-12T12:00:00Z', days_left: 29 },
  news: [
    news(1, { pinned: true, is_new: true }),
    news(2, { type: 'maintenance', is_new: true }),
    news(3, { type: 'event' }),
  ],
  streak: 6,
  quota: { used: 6, max_allowed: 10, unlimited: false, remaining: 4 },
  tickets_open: 1,
  ranking: {
    position: 5,
    total: 12,
    movement: 2,
    top3: [
      entry(1, 'Bob', { trophies_won: 4, avatar_effect: 'ranking' }),
      entry(2, 'Carol', { movement: 1, trophies_won: 2 }),
      entry(3, 'Dave', { movement: -1 }),
      entry(5, 'Alice', { movement: 2, is_current_user: true, tier: 'gold' }),
    ],
  },
  next_achievement: {
    id: 'test',
    name_key: 'portal.dailyDigest.sections.nextAchievement',
    description_key: null,
    icon: 'moon',
    tier: 1,
    progress: 8,
    threshold: 10,
    remaining: 2,
  },
  recent_adds: Array.from({ length: 8 }, (_, n) => ({
    tmdb_id: 12345 + n,
    emby_item_id: `e${n}`,
    title: `Test Movie ${n + 1}`,
    year: '2024',
    media_type: n % 3 ? 'movie' : 'tv',
    poster_url: null,
    date_created: '2026-11-12',
  })),
  for_you: [
    {
      kind: 'request_available',
      title: 'Test Movie',
      at: hoursAgo(5),
      tmdb_id: 12345,
      media_type: 'movie',
      ticket_id: null,
    },
    {
      kind: 'request_approved',
      title: 'Test Show',
      at: hoursAgo(6),
      tmdb_id: 678,
      media_type: 'tv',
      ticket_id: null,
    },
    {
      kind: 'ticket_reply',
      title: 'Test Movie',
      at: hoursAgo(2),
      tmdb_id: null,
      media_type: null,
      ticket_id: 42,
    },
  ],
  events: [
    { id: 1, title: 'Test party', kind: 'public', scheduled_at: '2026-11-21T20:00:00Z' },
    { id: 2, title: 'Test marathon', kind: 'private', scheduled_at: '2026-11-28T19:30:00Z' },
  ],
}

// Opens the window in its full or compact view, in French, without animations; `changes`
// replaces some of what the digest holds.
export async function openDigest(page, compact, changes = {}) {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await page.addInitScript(() => {
    window.localStorage.setItem('mediakeeper_locale', 'fr')
    // The greeting follows the hour and pushes the news down a phone: always the longest one.
    Date.prototype.getHours = () => 3
  })
  const tracker = await mockAuthenticatedPortal(page, {
    profile: { ...DEFAULT_VIEWER_PROFILE, language: 'fr' },
    pageHandlers: portalListsHandlers(),
    extraOverrides: [
      {
        name: 'portal-daily-digest-open',
        match: url => url.pathname === '/api/portal/daily-digest',
        handler: jsonResponse({
          dismissed: false,
          compact,
          member: DEFAULT_VIEWER_PROFILE.user_id,
          digest: { ...DIGEST, ...changes },
        }),
      },
    ],
  })
  await page.goto('/portal/lists')
  const dialog = page.getByRole('dialog', { name: "Quoi de neuf aujourd'hui ?" })
  await expect(dialog).toBeVisible()
  await expect(page.getByRole('switch', { name: 'Vue compacte' })).toHaveAttribute(
    'aria-checked',
    String(compact),
  )
  // They move the lines as they come: a place measured before would be wrong.
  await page.evaluate(() => document.fonts.ready.then(() => null))
  return tracker
}

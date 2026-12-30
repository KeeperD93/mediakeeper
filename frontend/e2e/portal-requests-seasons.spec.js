// The queue of requests: a series asked for with all its seasons shows every one of them.

import { test, expect } from '@playwright/test'
import { jsonResponse } from './_fixtures/api-mocks.js'
import { ADMIN_VIEWER_PROFILE, mockAuthenticatedPortal } from './_fixtures/portal-auth-mocks.js'

const SEASONS = 36
const REQUEST = {
  id: 1,
  tmdb_id: 12345,
  media_type: 'tv',
  title: 'Test Series',
  year: 1999,
  status: 'pending',
  poster_url: '',
  backdrop_url: '',
  retry_count: 0,
  created_at: '2026-01-01T12:00:00Z',
  updated_at: '2026-01-01T12:00:00Z',
  requester: { display_name: 'Alice', username: 'alice', avatar_url: null, tier: 'bronze' },
  requested_seasons: Array.from({ length: SEASONS }, (_, n) => ({
    season: n + 1,
    episodes: 'all',
  })),
}

for (const [width, height] of [
  [375, 667],
  [1366, 768],
]) {
  test(`all the seasons are in the row at ${width} × ${height}`, async ({ page }) => {
    await page.setViewportSize({ width, height })
    await mockAuthenticatedPortal(page, {
      profile: ADMIN_VIEWER_PROFILE,
      extraOverrides: [
        {
          name: 'queue',
          match: url => url.pathname === '/api/portal/requests/admin',
          handler: jsonResponse({ items: [REQUEST], total: 1 }),
        },
      ],
    })
    await page.goto('/portal/requests')
    const pills = page.locator('.arr-row-season-pill')
    await expect(pills).toHaveCount(SEASONS)

    // What goes past the row is cut: the last season has to be inside it, and nothing over its title.
    const [row, title, first, last] = await Promise.all(
      [page.locator('.arr-row'), page.locator('.arr-row-title'), pills.first(), pills.last()].map(
        one => one.boundingBox(),
      ),
    )
    expect(last.y + last.height).toBeLessThanOrEqual(row.y + row.height)
    expect(title.y).toBeGreaterThanOrEqual(row.y)
    expect(first.y).toBeGreaterThanOrEqual(title.y + title.height)
  })
}

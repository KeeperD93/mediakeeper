// « Who watched this title » on a title's page, at the two reference screen sizes:
// where the faces sit, what the window shows, and nothing at all for a member.

import { test, expect } from '@playwright/test'
import AxeBuilder from '@axe-core/playwright'
import { jsonResponse } from './_fixtures/api-mocks.js'
import {
  ADMIN_VIEWER_PROFILE,
  DEFAULT_VIEWER_PROFILE,
  mockAuthenticatedPortal,
} from './_fixtures/portal-auth-mocks.js'

const FILM = {
  id: 12345,
  tmdb_id: 12345,
  media_type: 'movie',
  title: 'Test Movie',
  year: '2024',
  overview: 'A drama.',
  poster: 'data:image/gif;base64,R0lGODlhAQABAAAAACw=',
  backdrop: '',
  genres: ['Drama'],
  videos: [{ key: 'abc' }],
  cast: [],
  directors: [],
  recommendations: [],
  // No « Report as adult » under the buttons: the faces are alone on their line.
  is_adult: true,
  adult_reported: false,
}

const VIEWERS_ROUTE = '/api/portal/catalog/viewers/movie/12345'

const VIEWERS = Array.from({ length: 30 }, (_, i) => ({
  user_id: i + 1,
  display_name: i ? `Viewer ${i + 1}` : 'A-very-long-public-name-without-any-space-to-break-on',
  badge: i === 1 ? 'admin' : null,
  avatar_url: null,
  tier: 'gold',
  progress: i % 4 === 3 ? 37 : 100,
  episodes_seen: null,
  completions: i % 4 === 3 ? 0 : 2,
  launches: 3,
  watched_seconds: 13200,
  last_watched_at: '2026-03-05T20:00:00+00:00',
}))

async function openTitle(page, profile) {
  const asked = []
  const at = (name, pathname, handler) => ({
    name,
    match: url => url.pathname === pathname,
    handler,
  })
  const tracker = await mockAuthenticatedPortal(page, {
    profile: { ...profile, language: 'en' },
    extraOverrides: [
      at('detail', '/api/portal/catalog/detail/movie/12345', jsonResponse(FILM)),
      at('trailer', '/api/portal/trailers/resolve', jsonResponse(null)),
      at('availability', '/api/portal/availability', jsonResponse({ results: {} })),
      at('request-status', '/api/portal/requests/batch-status', jsonResponse({ results: {} })),
      at('viewers', VIEWERS_ROUTE, route => {
        asked.push(route.request().url())
        return jsonResponse({ viewers: VIEWERS, episodes_available: null })(route)
      }),
    ],
  })
  await page.goto('/portal/media/movie/12345')
  await expect(page.getByRole('heading', { name: 'Test Movie' })).toBeVisible()
  return { asked, tracker }
}

const faces = page => page.getByRole('button', { name: 'Watched by 23 people, see the details' })

for (const [width, height] of [
  [375, 667],
  [1366, 768],
]) {
  test.describe(`Who watched a title, ${width} × ${height}`, () => {
    test.use({ viewport: { width, height } })

    test('an administrator sees the faces clear of the buttons, then the list', async ({
      page,
    }) => {
      const { tracker } = await openTitle(page, ADMIN_VIEWER_PROFILE)

      const box = await faces(page).boundingBox()
      const buttons = await page.locator('.vmd2-actions').boundingBox()
      expect(box.height).toBeGreaterThanOrEqual(44)
      expect(box.y).toBeGreaterThanOrEqual(buttons.y + buttons.height)
      expect(box.x).toBeGreaterThanOrEqual(0)
      expect(box.x + box.width).toBeLessThanOrEqual(width)
      if (width >= 768) expect(box.x).toBeGreaterThan(width / 2)
      await expect(faces(page)).toContainText('+18')

      await faces(page).click()
      const dialog = page.getByRole('dialog', { name: 'Who watched this title?' })
      await expect(dialog.getByRole('listitem').first()).toBeVisible()
      await expect(dialog.getByRole('button', { name: 'Close' })).toBeFocused()

      // The list scrolls inside the window, which fits the screen; nothing sticks out sideways.
      const list = dialog.locator('.tvw-body')
      const scroll = await list.evaluate(el => ({
        tall: el.scrollHeight > el.clientHeight,
        wide: el.scrollWidth > el.clientWidth,
      }))
      expect(scroll).toEqual({ tall: true, wide: false })
      // Polled: the window slides in.
      await expect
        .poll(async () => {
          const panel = await dialog.boundingBox()
          return panel.y >= 0 && panel.y + panel.height <= height + 1
        })
        .toBe(true)
      await page.keyboard.press('Tab')
      await expect(list).toBeFocused()
      await page.keyboard.press('End')
      await expect(dialog.getByText('Viewer 30')).toBeInViewport()

      const results = await new AxeBuilder({ page }).include('.tvw').include('.tvp').analyze()
      expect(results.violations, JSON.stringify(results.violations, null, 2)).toEqual([])

      await page.keyboard.press('Escape')
      await expect(dialog).toHaveCount(0)
      await expect(faces(page)).toBeFocused()
      expect(tracker.unexpected).toEqual([])
    })

    test('a member sees nothing, and nothing is asked', async ({ page }) => {
      const { asked, tracker } = await openTitle(page, DEFAULT_VIEWER_PROFILE)
      await page.waitForLoadState('networkidle')

      await expect(page.locator('.tvp')).toHaveCount(0)
      expect(asked).toEqual([])
      expect(tracker.unexpected).toEqual([])
    })
  })
}

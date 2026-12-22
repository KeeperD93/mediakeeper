// « Report as adult » on a title's page, from the click to what the page says
// afterwards, for a member and for an admin, at the two reference screen sizes.

import { test, expect } from '@playwright/test'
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
  poster: '',
  backdrop: '',
  genres: ['Drama'],
  videos: [],
  cast: [],
  directors: [],
  recommendations: [],
  is_adult: false,
  adult_reported: false,
}

const REPORT_ROUTE = '/api/portal/catalog/adult-report'

async function openTitle(page, { profile = DEFAULT_VIEWER_PROFILE, answer }) {
  const sent = []
  // What the server remembers between two visits.
  const film = { ...FILM }
  const at = (name, pathname, handler) => ({
    name,
    match: url => url.pathname === pathname,
    handler,
  })
  const tracker = await mockAuthenticatedPortal(page, {
    profile: { ...profile, language: 'en' },
    extraOverrides: [
      at('detail', '/api/portal/catalog/detail/movie/12345', route => jsonResponse(film)(route)),
      at('trailer', '/api/portal/trailers/resolve', jsonResponse(null)),
      at('availability', '/api/portal/availability', jsonResponse({ results: {} })),
      at('request-status', '/api/portal/requests/batch-status', jsonResponse({ results: {} })),
      at(
        'viewers',
        '/api/portal/catalog/viewers/movie/12345',
        jsonResponse({ viewers: [], episodes_available: null }),
      ),
      at('adult-report', REPORT_ROUTE, route => {
        sent.push(route.request().postDataJSON())
        if (answer === 'confirmed') film.is_adult = true
        else film.adult_reported = true
        return jsonResponse({ status: answer })(route)
      }),
    ],
  })
  await page.goto('/portal/media/movie/12345')
  await expect(page.getByRole('heading', { name: 'Test Movie' })).toBeVisible()
  return { sent, tracker }
}

const reportButton = page => page.getByRole('button', { name: 'Report as adult' })

for (const [width, height] of [
  [375, 667],
  [1366, 768],
]) {
  test.describe(`Reporting a title as adult, ${width} × ${height}`, () => {
    test.use({ viewport: { width, height } })

    test('a member reports it once, and the page remembers', async ({ page }) => {
      const { sent, tracker } = await openTitle(page, { answer: 'received' })

      const box = await reportButton(page).boundingBox()
      expect(box.height).toBeGreaterThanOrEqual(44)
      expect(box.x).toBeGreaterThanOrEqual(0)
      expect(box.x + box.width).toBeLessThanOrEqual(width)

      await reportButton(page).click()
      await expect(page.getByRole('dialog')).toContainText('Test Movie')
      expect(sent).toEqual([])
      await page.getByRole('dialog').getByRole('button', { name: 'Report', exact: true }).click()

      // The keyboard goes on from the words that replaced the button.
      await expect(page.getByText('Reported, waiting for review')).toBeFocused()
      await expect(reportButton(page)).toHaveCount(0)
      expect(sent).toEqual([{ tmdb_id: 12345, media_type: 'movie' }])

      await page.reload()
      await expect(page.getByText('Reported, waiting for review')).toBeVisible()
      await expect(reportButton(page)).toHaveCount(0)
      expect(tracker.unexpected).toEqual([])
    })

    test('an admin hides it at once and can still request it', async ({ page }) => {
      const { sent } = await openTitle(page, {
        profile: ADMIN_VIEWER_PROFILE,
        answer: 'confirmed',
      })

      await reportButton(page).click()
      await page.getByRole('dialog').getByRole('button', { name: 'Hide the title' }).click()

      // Exact: the toast says nearly the same.
      await expect(
        page.getByText('Hidden from those who hide adult content', { exact: true }),
      ).toBeFocused()
      await expect(reportButton(page)).toHaveCount(0)
      expect(sent).toHaveLength(1)
      await expect(page.getByRole('button', { name: 'Request', exact: true })).toBeEnabled()
    })
  })
}

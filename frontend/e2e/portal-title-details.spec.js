// The « Details » box of a title's page: on each line, the label and its value sit apart, on one rule.

import { test, expect } from '@playwright/test'
import { jsonResponse } from './_fixtures/api-mocks.js'
import { DEFAULT_VIEWER_PROFILE, mockAuthenticatedPortal } from './_fixtures/portal-auth-mocks.js'

const FILM = {
  id: 12345,
  tmdb_id: 12345,
  media_type: 'movie',
  title: 'Test Movie',
  year: '2024',
  overview: 'A drama.',
  poster: 'data:image/gif;base64,R0lGODlhAQABAAAAACw=',
  backdrop: '',
  status: 'Released',
  release_date: '2024-12-22',
  original_language: 'en',
  countries: ['US'],
  budget: 120000000,
  genres: ['Drama'],
  videos: [],
  cast: [],
  directors: [],
  recommendations: [],
}

const at = (name, pathname, handler) => ({ name, match: url => url.pathname === pathname, handler })

// Of each line: how far its two rules are from each other, and the room between the two texts.
const lines = page =>
  page.locator('.vmd2-facts-list').evaluate(list => {
    const textOf = el => {
      const range = document.createRange()
      range.selectNodeContents(el)
      return range.getBoundingClientRect()
    }
    return [...list.querySelectorAll('dt')].map(label => {
      const value = label.nextElementSibling
      return {
        apart: Math.abs(
          label.getBoundingClientRect().bottom - value.getBoundingClientRect().bottom,
        ),
        room: textOf(value).left - textOf(label).right,
      }
    })
  })

for (const [width, height] of [
  [375, 667],
  [768, 1024],
  [1366, 768],
  [1600, 900],
]) {
  test(`the details line up at ${width} × ${height}`, async ({ page }) => {
    await page.setViewportSize({ width, height })
    await mockAuthenticatedPortal(page, {
      // The longest labels.
      profile: { ...DEFAULT_VIEWER_PROFILE, language: 'fr' },
      extraOverrides: [
        at('detail', '/api/portal/catalog/detail/movie/12345', jsonResponse(FILM)),
        at('trailer', '/api/portal/trailers/resolve', jsonResponse(null)),
        at('availability', '/api/portal/availability', jsonResponse({ results: {} })),
        at('request-status', '/api/portal/requests/batch-status', jsonResponse({ results: {} })),
      ],
    })
    await page.goto('/portal/media/movie/12345')
    await expect(page.locator('.vmd2-facts-list')).toContainText('Langue originale')

    const measured = await lines(page)
    expect(measured.length).toBeGreaterThanOrEqual(4)
    for (const { apart, room } of measured) {
      expect(apart).toBeLessThanOrEqual(0.5)
      expect(room).toBeGreaterThanOrEqual(8)
    }
  })
}

test('without a poster, the title and its summary take the whole banner', async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 })
  await mockAuthenticatedPortal(page, {
    extraOverrides: [
      at(
        'detail',
        '/api/portal/catalog/detail/movie/12345',
        jsonResponse({ ...FILM, poster: '', title: 'A Rather Long Title For A Test Movie' }),
      ),
      at('trailer', '/api/portal/trailers/resolve', jsonResponse(null)),
      at('availability', '/api/portal/availability', jsonResponse({ results: {} })),
      at('request-status', '/api/portal/requests/batch-status', jsonResponse({ results: {} })),
    ],
  })
  await page.goto('/portal/media/movie/12345')
  const { width } = await page.locator('.vmd2-hero-info').boundingBox()
  expect(width).toBeGreaterThan(900)
})

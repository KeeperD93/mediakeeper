// A trailer that YouTube refuses gives way to the next one by itself. YouTube is played here by a
// page that answers as its embed does; the title and its trailers are fictional.

import { test, expect } from '@playwright/test'
import { jsonResponse } from './_fixtures/api-mocks.js'
import { DEFAULT_VIEWER_PROFILE, mockAuthenticatedPortal } from './_fixtures/portal-auth-mocks.js'

const YOUTUBE = 'https://www.youtube-nocookie.com'
const TITLE = {
  id: 12345,
  tmdb_id: 12345,
  media_type: 'movie',
  title: 'Test Movie',
  year: '2024',
  overview: 'A drama.',
  poster: 'data:image/gif;base64,R0lGODlhAQABAAAAACw=',
  backdrop: '',
  genres: ['Drama'],
  videos: [],
  cast: [],
  directors: [],
  recommendations: [],
  is_adult: true,
  adult_reported: false,
}

/** Its embed says nothing until the page asks, then plays the video or refuses it. */
const embed =
  isRefused => `<!doctype html><title>Embed</title><p>${isRefused ? 'Video unavailable' : 'Playing'}</p>
<script>
addEventListener('message', event => {
  if (JSON.parse(event.data).event !== 'listening') return
  const news = ${isRefused} ? { event: 'onError', info: 150 } : { event: 'onStateChange', info: 1 }
  event.source.postMessage(JSON.stringify({ ...news, id: 1 }), event.origin)
})
</script>`

async function openTitle(page, refused) {
  const at = (name, pathname, body) => ({
    name,
    match: url => url.pathname === pathname,
    handler: jsonResponse(body),
  })
  const candidates = ['first', 'second'].map(key => ({
    source: 'youtube',
    url: `${YOUTUBE}/embed/${key}`,
    key,
    language: 'en',
    name: `Trailer ${key}`,
  }))
  await mockAuthenticatedPortal(page, {
    profile: { ...DEFAULT_VIEWER_PROFILE, language: 'en' },
    extraOverrides: [
      at('detail', '/api/portal/catalog/detail/movie/12345', TITLE),
      at('trailer', '/api/portal/trailers/resolve', { trailer: candidates[0], candidates }),
      at('availability', '/api/portal/availability', { results: {} }),
      at('request-status', '/api/portal/requests/batch-status', { results: {} }),
    ],
  })
  await page.route(`${YOUTUBE}/**`, route => {
    const key = new URL(route.request().url()).pathname.split('/').pop()
    return route.fulfill({ contentType: 'text/html', body: embed(refused.includes(key)) })
  })
  await page.goto('/portal/media/movie/12345')
  await page.getByRole('button', { name: 'Trailer' }).click()
}

test('the next trailer plays when the first one is refused', async ({ page }) => {
  await openTitle(page, ['first'])

  await expect(page.locator('iframe')).toHaveAttribute('src', /embed\/second/)
  await expect(page.frameLocator('iframe').getByText('Playing')).toBeVisible()
  await expect(page.locator('.pt-tlb-wait')).toHaveCount(0)
})

test('a title whose trailers are all refused says so, and gives the page back', async ({
  page,
}) => {
  await openTitle(page, ['first', 'second'])

  await expect(
    page.getByText('None of the trailers of this title can be played here.'),
  ).toBeVisible()
  await expect(page.locator('.pt-tlb')).toHaveCount(0)
  await expect(page.getByRole('heading', { name: 'Test Movie' })).toBeInViewport()
})

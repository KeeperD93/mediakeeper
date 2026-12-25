// Following a series and waiting for a film, from the title's page to the lists and the
// calendar, at the two reference screen sizes.

import AxeBuilder from '@axe-core/playwright'
import { test, expect } from '@playwright/test'
import { jsonResponse } from './_fixtures/api-mocks.js'
import {
  ADMIN_VIEWER_PROFILE,
  DEFAULT_VIEWER_PROFILE,
  mockAuthenticatedPortal,
  portalListsHandlers,
} from './_fixtures/portal-auth-mocks.js'

const title = (tmdb_id, media_type, name, more = {}) => ({
  id: tmdb_id,
  tmdb_id,
  media_type,
  title: name,
  year: '2027',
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
  ...more,
})
const SHOW = title(501, 'tv', 'Test Show with a name long enough to need two lines on a phone')
const FILM = title(601, 'movie', 'Test Movie', { to_come: true, release_day: '2027-03-10' })
const COLLECTION_OF = { tv: 'series', movie: 'releases' }
const PAGE = 50
const many = (media_type, more = {}) =>
  Array.from({ length: PAGE + 2 }, (_, i) => ({
    tmdb_id: 1000 + i,
    media_type,
    title: `Test title ${i + 1}`,
    poster_url: null,
    ...more,
  }))

async function openPortal(
  page,
  { language = 'en', profile = DEFAULT_VIEWER_PROFILE, ...before } = {},
) {
  // What the server remembers from one page to the next.
  const kept = { series: [], releases: [], ...before }
  const at = (name, match, handler) => ({ name, match, handler })
  const is = pathname => url => url.pathname === pathname
  const pages = [SHOW, FILM].map(media => {
    const { tmdb_id: id, media_type: type } = media
    const followed = () => kept[COLLECTION_OF[type]].some(item => item.tmdb_id === id)
    return at(`detail-${type}`, is(`/api/portal/catalog/detail/${type}/${id}`), route =>
      jsonResponse({ ...media, followed: followed() })(route),
    )
  })
  const collections = Object.values(COLLECTION_OF).map(name =>
    at(`follows-${name}`, is(`/api/portal/follows/${name}`), route => {
      const start = Number(new URL(route.request().url()).searchParams.get('cursor'))
      const end = start + PAGE
      return jsonResponse({
        items: kept[name].slice(start, end),
        next_cursor: end < kept[name].length ? String(end) : null,
      })(route)
    }),
  )
  const changes = [SHOW, FILM].map(media => {
    const { tmdb_id, media_type, release_day: release_date = null } = media
    const name = COLLECTION_OF[media_type]
    return at(`follow-${name}`, is(`/api/portal/follows/${name}/${tmdb_id}`), route => {
      const item = { tmdb_id, media_type, title: media.title, poster_url: null }
      kept[name] =
        route.request().method() === 'POST' ? [{ ...item, release_date, is_out: false }] : []
      return jsonResponse({ success: true })(route)
    })
  })
  const tracker = await mockAuthenticatedPortal(page, {
    profile: { ...profile, language },
    pageHandlers: portalListsHandlers(),
    extraOverrides: [
      ...pages,
      ...collections,
      ...changes,
      at('trailer', is('/api/portal/trailers/resolve'), jsonResponse(null)),
      at('availability', is('/api/portal/availability'), jsonResponse({ results: {} })),
      at('statuses', is('/api/portal/requests/batch-status'), jsonResponse({ results: {} })),
      at(
        'viewers',
        url => url.pathname.startsWith('/api/portal/catalog/viewers/'),
        jsonResponse({ viewers: [], episodes_available: null }),
      ),
    ],
  })
  return { kept, tracker }
}

for (const [width, height] of [
  [375, 667],
  [1366, 768],
]) {
  test.describe(`Titles a member keeps an eye on, ${width} × ${height}`, () => {
    test.use({ viewport: { width, height } })

    async function expectReachable(locator) {
      await expect(locator).toBeVisible()
      const box = await locator.boundingBox()
      expect(box.height).toBeGreaterThanOrEqual(44)
      expect(box.x).toBeGreaterThanOrEqual(0)
      expect(box.x + box.width).toBeLessThanOrEqual(width)
    }

    test('a series is followed from its page, then left from the lists', async ({ page }) => {
      const { kept, tracker } = await openPortal(page)
      await page.goto('/portal/media/tv/501')
      const button = page.getByRole('button', { name: 'Follow', exact: true })
      await expectReachable(button)

      await button.click()
      const following = page.getByRole('button', { name: 'Following', exact: true })
      await expect(following).toBeFocused()
      await page.reload()
      await expectReachable(following)

      await page.goto('/portal/lists')
      await page.getByRole('tab', { name: 'Followed' }).click()
      await expect(page.getByRole('link', { name: SHOW.title })).toBeVisible()
      const stop = page.getByRole('button', { name: `Stop following ${SHOW.title}` })
      await expectReachable(stop)
      const { violations } = await new AxeBuilder({ page }).include('.flw').analyze()
      expect(violations).toEqual([])

      await stop.click()
      await expect(page.getByText('You follow no series yet.')).toBeVisible()
      expect(kept.series).toEqual([])
      expect(tracker.unexpected).toEqual([])
    })

    test('a film to come is waited for, and shows in the calendar', async ({ page }) => {
      const { tracker } = await openPortal(page)
      await page.goto('/portal/media/movie/601')
      const button = page.getByRole('button', { name: "Tell me when it's out" })
      await expectReachable(button)
      await button.click()
      await expect(page.getByText('You will be told on March 10, 2027')).toBeVisible()
      await expect(page.getByRole('button', { name: 'Reminder on' })).toBeVisible()

      // On a phone, the calendar is a line of the avatar's menu.
      if (width >= 768) await page.locator('.pt-cal-trigger').click()
      else {
        await page.locator('.pt-avatar-trigger').click()
        await page.locator('.pt-avatar-pop-item', { hasText: 'Calendar' }).click()
      }

      const calendar = page.locator('.pt-cal-popup')
      // Still sliding in, it measures a hair less and reads as too pale.
      await expect(calendar).not.toHaveClass(/pt-cal-pop-/)
      const line = calendar.getByRole('link', { name: 'Test Movie' })
      await expect(line).toContainText('Out on March 10, 2027')
      await expectReachable(calendar.getByRole('button', { name: /^Cancel the reminder/ }))
      const { violations } = await new AxeBuilder({ page }).include('.flw').analyze()
      expect(violations).toEqual([])

      await line.click()
      await expect(calendar).toHaveCount(0)
      expect(tracker.unexpected).toEqual([])
    })
  })
}

// An administrator has one tab more than a member.
for (const [language, tab, more] of [
  ['fr', 'Suivies', 'Charger plus'],
  ['en', 'Followed', 'Load more'],
]) {
  for (const [width, height] of [
    [320, 568],
    [375, 667],
    [1366, 768],
  ]) {
    test(`nothing is cut nor covered, ${language}, ${width} × ${height}`, async ({ page }) => {
      await page.setViewportSize({ width, height })
      await openPortal(page, {
        language,
        profile: ADMIN_VIEWER_PROFILE,
        series: many('tv'),
        releases: many('movie', { release_date: null, is_out: false }),
      })

      /** The page scrolled to its end, nothing fixed sits on the control: neither the bar nor the "+". */
      async function expectFreeAtTheEnd(locator) {
        await expect(locator).toBeVisible()
        await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight))
        await expect
          .poll(() =>
            locator.evaluate(el => {
              const { left, top, width: w, height: h } = el.getBoundingClientRect()
              return [0.15, 0.5, 0.85].flatMap(x =>
                [0.15, 0.5, 0.85].filter(
                  y => !el.contains(document.elementFromPoint(left + w * x, top + h * y)),
                ),
              ).length
            }),
          )
          .toBe(0)
      }

      async function expectWholeListReachable() {
        await expect(page.locator('.flw-item')).toHaveCount(PAGE)
        const loadMore = page.getByRole('button', { name: more })
        await expectFreeAtTheEnd(loadMore)
        await loadMore.click()
        await expect(page.locator('.flw-item')).toHaveCount(PAGE + 2)
        await expect(loadMore).toHaveCount(0)
        await expectFreeAtTheEnd(page.locator('.flw-remove').last())
      }

      await page.goto('/portal/lists')
      await page.getByRole('tab', { name: tab }).click()
      await page.evaluate(() => document.fonts.ready)
      const cut = await page
        .locator('.mk-tab-label')
        .evaluateAll(labels =>
          labels.filter(el => el.scrollWidth > el.clientWidth).map(el => el.textContent),
        )
      expect(cut).toEqual([])
      await expectWholeListReachable()

      await page.goto('/portal/calendar')
      await expectWholeListReachable()
    })
  }
}

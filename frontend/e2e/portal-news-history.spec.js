// « News and polls »: reached from the window of the day and from the menu of the avatar, and
// readable on a phone, a laptop and a wide screen. Fictional news, every API call mocked.

import { test, expect } from '@playwright/test'
import AxeBuilder from '@axe-core/playwright'
import { jsonResponse } from './_fixtures/api-mocks.js'
import {
  DEFAULT_VIEWER_PROFILE,
  mockAuthenticatedPortal,
  portalListsHandlers,
} from './_fixtures/portal-auth-mocks.js'
import { DIGEST, openDigest } from './_fixtures/portal-daily-digest.js'

const LONG = 'A very long title that goes on and on, far past the width of any phone there is'
const news = (id, changes) => ({
  ...DIGEST.news[0],
  id,
  title: `News ${id}`,
  live: true,
  reactions: { counts: { like: 12, party: 3 }, mine: 'party' },
  ...changes,
})
const poll = (id, changes) => ({
  id,
  question: `Poll ${id}?`,
  description: 'Said with it',
  options: ['Comedy', 'Drama'],
  free_text: true,
  multiple: false,
  anonymous: true,
  results_visible: true,
  names_visible: false,
  revision: 1,
  open: false,
  ends_at: '2026-11-20T18:30:00+00:00',
  ends_local: '2026-11-20T19:30:00',
  voters: 3,
  votes: [2, 0, 1],
  leading: [0],
  shows_names: false,
  ...changes,
})
const listOf = (kind, items) => ({
  name: `portal-${kind}-history`,
  match: url => url.pathname === `/api/portal/${kind}/history`,
  handler: jsonResponse({
    items,
    next_cursor: null,
    has_more: false,
    total: items.length,
    member: DEFAULT_VIEWER_PROFILE.user_id,
  }),
})
const history = [
  listOf('news', [news(3, { title: LONG }), news(2, { live: false })]),
  listOf('polls', [poll(9, { question: LONG }), poll(8)]),
]

const pageTitle = page => page.getByRole('heading', { level: 1, name: 'Actualités et sondages' })

// One load a test: on WebKit, the second goes through the worker of the app, past the mocks.
async function openPage(page, { path = '/portal/news', lists = history } = {}) {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await page.addInitScript(() => window.localStorage.setItem('mediakeeper_locale', 'fr'))
  const tracker = await mockAuthenticatedPortal(page, {
    profile: { ...DEFAULT_VIEWER_PROFILE, language: 'fr' },
    pageHandlers: portalListsHandlers(),
    extraOverrides: lists,
  })
  await page.goto(path)
  return tracker
}

test.beforeEach(({ page: _page }, testInfo) => {
  test.skip(testInfo.project.name !== 'chromium-desktop', 'sizes are set by the test')
})

for (const [width, height] of [
  [390, 844],
  [1366, 768],
  [2560, 1325],
]) {
  test(`both sides read well at ${width} by ${height}`, async ({ page }) => {
    await page.setViewportSize({ width, height })
    const tracker = await openPage(page)
    await expect(pageTitle(page)).toBeVisible()
    const title = await pageTitle(page).boundingBox()
    const bar = await page.getByRole('navigation').first().boundingBox()
    expect(title.y).toBeGreaterThanOrEqual(bar.y + bar.height)
    for (const [side, item] of [
      ['Actualités', LONG],
      ['Sondages terminés', LONG],
    ]) {
      await page.getByRole('button', { name: side, exact: true }).click()
      const row = page.locator('#main-content').getByRole('button', { name: new RegExp(item) })
      await row.click()
      await expect(row).toHaveAttribute('aria-expanded', 'true')
      // The page clips what goes past it: each card is measured, not the page.
      const edges = await page.locator('.dd-more-item').evaluateAll(cards =>
        cards.map(card => {
          const { left, right } = card.getBoundingClientRect()
          return [Math.round(left), Math.round(right)]
        }),
      )
      const column = Math.min(width, 880) - 28
      for (const [left, right] of edges) {
        expect(left).toBeGreaterThan(0)
        expect(right).toBeLessThan(width)
        expect(Math.abs(right - left - column)).toBeLessThanOrEqual(16)
      }
      const results = await new AxeBuilder({ page }).include('#main-content').analyze()
      expect(results.violations, JSON.stringify(results.violations, null, 2)).toEqual([])
    }
    expect(tracker.unexpected).toEqual([])
  })
}

for (const [width, height] of [
  [320, 568],
  [390, 844],
  [768, 1024],
  [1024, 768],
]) {
  test(`at the end of the page, the thumb is clear of the owl at ${width} by ${height}`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height })
    const items = Array.from({ length: 15 }, (_, n) => news(15 - n))
    await openPage(page, { lists: [listOf('news', items)] })
    await page.getByRole('button', { name: /News 1 / }).click()
    const thumb = page.getByRole('button', { name: "J'aime" })
    await expect(thumb).toBeVisible()
    await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight))
    const owl = await page.locator('.pt-fab-main').boundingBox()
    const { x, y, width: wide, height: tall } = await thumb.boundingBox()
    const isApart = x + wide <= owl.x || y + tall <= owl.y
    expect(isApart, `thumb ${[x, y]}, owl ${[owl.x, owl.y]}`).toBe(true)
  })
}

for (const compact of [false, true]) {
  test(`the window of the day leads there, ${compact ? 'compact' : 'full'} view`, async ({
    page,
  }) => {
    await openDigest(page, compact)
    for (const { name, match, handler } of history) {
      await page.route(url => match(url), handler, { name })
    }
    await page.route('**/api/portal/daily-digest/dismiss', jsonResponse({ success: true }))
    const link = page.getByRole('link', { name: 'Actualités et sondages' })
    expect(Math.round((await link.boundingBox()).height)).toBeGreaterThanOrEqual(44)
    await link.click()
    await expect(page).toHaveURL(/\/portal\/news$/)
    await expect(page.getByRole('dialog')).toBeHidden()
    await expect(page.getByRole('button', { name: new RegExp(LONG) })).toBeVisible()
  })
}

test('the menu of the avatar leads there too', async ({ page }) => {
  await openPage(page, { path: '/portal/lists' })
  await page.getByRole('button', { name: 'Menu du compte' }).click()
  await page.getByRole('button', { name: 'Actualités et sondages' }).click()
  await expect(page).toHaveURL(/\/portal\/news$/)
  await expect(pageTitle(page)).toBeVisible()
})

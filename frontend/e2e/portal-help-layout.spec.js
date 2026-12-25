// The help of the portal: nothing under its close button while it scrolls, every category at a
// glance on a phone, and the markers of the lists.

import { test, expect } from '@playwright/test'
import AxeBuilder from '@axe-core/playwright'
import { jsonResponse } from './_fixtures/api-mocks.js'
import {
  DEFAULT_VIEWER_PROFILE,
  mockAuthenticatedPortal,
  portalTicketsHandlers,
} from './_fixtures/portal-auth-mocks.js'

const LONG = '<p>Some words to fill the page with.</p>'.repeat(60)
const article = (id, category) => ({
  id,
  category,
  slug: `article-${id}`,
  icon: 'Bell',
  sort_order: id,
  title: 'A rather long title, which could reach the button that closes the window',
  body_html: `<ol><li>First step</li><li>Second step</li></ol><ul><li>One thing</li></ul>${LONG}`,
  lang: 'en',
  available_langs: ['en', 'fr'],
})

async function openHelp(page) {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await mockAuthenticatedPortal(page, {
    profile: { ...DEFAULT_VIEWER_PROFILE },
    pageHandlers: portalTicketsHandlers(),
    extraOverrides: [
      {
        name: 'help',
        match: url => url.pathname === '/api/portal/help/articles',
        handler: jsonResponse({ items: [article(1, 'general'), article(2, 'misc')] }),
      },
    ],
  })
  await page.goto('/portal/tickets')
  await page.locator('.pt-avatar-trigger').click()
  await page.getByText('Help', { exact: true }).click()
  await page.locator('.pt-help-card-main').click()
  await expect(page.locator('.pt-help-card-content')).toBeVisible()
  // The article unfolds: nothing scrolls before its end.
  await expect
    .poll(() => page.locator('.pt-help-content').evaluate(el => el.scrollHeight - el.clientHeight))
    .toBeGreaterThan(1000)
}

test.beforeEach(({ page: _page }, testInfo) => {
  test.skip(testInfo.project.name !== 'chromium-desktop', 'sizes are set by the test')
})

for (const [width, height] of [
  [375, 667],
  [820, 1180],
  [1366, 768],
]) {
  test(`keeps its close button clear at ${width} by ${height}`, async ({ page }) => {
    await page.setViewportSize({ width, height })
    await openHelp(page)

    for (const top of [0, 300, 100_000]) {
      const scrolled = await page.locator('.pt-help-content').evaluate((el, y) => {
        el.scrollTo(0, y)
        return el.scrollTop
      }, top)
      if (top) expect(scrolled).toBeGreaterThan(200)
      const under = await page.evaluate(() => {
        const button = document.querySelector('.pt-help-close').getBoundingClientRect()
        const words = document.querySelectorAll(
          '.pt-help-card, .pt-help-results-head, .pt-help-side-title, .pt-help-search, .pt-help-cat',
        )
        const text = document.querySelector('.pt-help-content').getBoundingClientRect()
        return [...words].filter(el => {
          const box = el.getBoundingClientRect()
          // What scrolled away behind the top is not on the screen.
          const upper = el.closest('.pt-help-content') ? Math.max(box.top, text.top) : box.top
          return (
            box.right > button.left &&
            box.left < button.right &&
            box.bottom > button.top &&
            upper < button.bottom
          )
        }).length
      })
      expect(under, `scrolled by ${top}`).toBe(0)
    }
    for (const category of await page.locator('.pt-help-cat').all())
      await expect(category).toBeInViewport({ ratio: 1 })
  })
}

test('numbers the steps and marks the lines of a list', async ({ page }) => {
  await openHelp(page)
  const marker = tag =>
    page.locator(`.pt-help-article-body ${tag}`).evaluate(el => getComputedStyle(el).listStyleType)
  expect([await marker('ol'), await marker('ul')]).toEqual(['decimal', 'disc'])

  const { violations } = await new AxeBuilder({ page }).include('.pt-help-overlay').analyze()
  expect(violations.filter(({ impact }) => impact === 'critical' || impact === 'serious')).toEqual(
    [],
  )
})

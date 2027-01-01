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

/** How each of them stands out of what is behind it: words in a gradient, by its last colour. */
const contrasts = (page, selectors) =>
  page.evaluate(wanted => {
    const read = colour => {
      const [r, g, b, a = 1] = colour.match(/[\d.]+/g).map(Number)
      return [r, g, b, a]
    }
    const behind = el => {
      const layers = []
      for (let at = el; at; at = at.parentElement) {
        const layer = read(getComputedStyle(at).backgroundColor)
        if (layer[3]) layers.push(layer)
        if (layer[3] === 1) break
      }
      return layers.reduceRight((under, [r, g, b, a]) =>
        [r, g, b].map((one, n) => one * a + under[n] * (1 - a)),
      )
    }
    const light = colour => {
      const [r, g, b] = colour.map(one => {
        const part = one / 255
        return part <= 0.04045 ? part / 12.92 : ((part + 0.055) / 1.055) ** 2.4
      })
      return 0.2126 * r + 0.7152 * g + 0.0722 * b
    }
    return wanted.map(selector => {
      const el = document.querySelector(selector)
      const { color, backgroundImage } = getComputedStyle(el)
      const words = backgroundImage.match(/rgba?\([^)]*\)/g)?.at(-1) ?? color
      const [low, high] = [light(read(words)), light(behind(el))].sort((a, b) => a - b)
      return (high + 0.05) / (low + 0.05)
    })
  }, selectors)

test('the category, the icon and the title of what a search finds can be read', async ({
  page,
}) => {
  await openHelp(page)
  await page.locator('.pt-help-search input').fill('rather long')
  await expect(page.locator('.pt-help-card-cat').first()).toBeVisible()
  const each = ['.pt-help-card-cat', '.pt-help-card-icon', '.pt-help-card-title']
  for (const [n, contrast] of (await contrasts(page, each)).entries())
    expect(contrast, each[n]).toBeGreaterThan(4.5)

  const count = page.getByRole('heading', { name: '2 results', exact: true })
  const [words, card] = [
    await count.boundingBox(),
    await page.locator('.pt-help-card').first().boundingBox(),
  ]
  expect(card.y - words.y - words.height).toBeGreaterThan(8)
})

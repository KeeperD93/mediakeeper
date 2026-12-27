// The summary of a year in review, and the way to it from My profile, at the two reference
// screen sizes. Its scenes are in portal-year-scenes.spec.js.

import AxeBuilder from '@axe-core/playwright'
import { test, expect } from '@playwright/test'
import { jsonResponse } from './_fixtures/api-mocks.js'
import { DEFAULT_VIEWER_PROFILE, mockAuthenticatedPortal } from './_fixtures/portal-auth-mocks.js'
import { YEAR, yearHandlers } from './_fixtures/portal-year-in-review.js'

const SUMMARY = '/portal/wrapped?view=summary'

async function openPortal(page, { language = 'en', ...options } = {}) {
  return mockAuthenticatedPortal(page, {
    profile: { ...DEFAULT_VIEWER_PROFILE, language },
    pageHandlers: yearHandlers(options),
  })
}

/** What sticks out of the window, which the root of the page cuts without a sign, and the
 * figures that stick out of their tile. */
async function stickingOut(page) {
  return page.locator('.yr *').evaluateAll(elements =>
    elements
      .filter(el => {
        const box = el.getBoundingClientRect()
        const outside = box.width > 0 && (box.left < -0.5 || box.right > window.innerWidth + 0.5)
        return outside || (el.tagName === 'DD' && el.scrollWidth > el.clientWidth)
      })
      .map(el => el.textContent),
  )
}

for (const [width, height] of [
  [375, 667],
  [1366, 768],
]) {
  test.describe(`Year in review, ${width}×${height}`, () => {
    test.use({ viewport: { width, height } })

    test('is reached from My profile and goes from year to year', async ({ page }) => {
      const tracker = await openPortal(page)
      await page.goto('/portal/me')
      await page.getByRole('link', { name: 'Year in review' }).click()

      await expect(page).toHaveURL(/\/portal\/wrapped$/)
      await expect(page).toHaveTitle(/Year in review/)
      // It opens on the scenes, the bar of the portal out of sight behind them.
      await expect(page.getByRole('dialog', { name: 'Your 2026 in figures' })).toBeVisible()
      await page.getByRole('button', { name: 'See the summary' }).click()
      await expect(page).toHaveURL(/view=summary/)
      await expect(page.getByRole('heading', { level: 1 })).toHaveText('Year in review')
      await expect(page.getByText('Your 2026 in figures')).toBeVisible()
      await expect(page.getByText('In progress', { exact: true })).toBeVisible()

      await page.getByRole('link', { name: '2025' }).click()
      await expect(page).toHaveURL(/\?year=2025&view=summary$/)
      await expect(page.getByText('Your 2025 in figures')).toBeVisible()
      await expect(page.getByText('In progress', { exact: true })).toBeHidden()

      // A step back is a year back, and the address of a year opens on it.
      await page.goBack()
      await expect(page.getByText('Your 2026 in figures')).toBeVisible()
      await page.goto('/portal/wrapped?year=2025')
      await expect(page.getByRole('dialog', { name: 'Your 2025 in figures' })).toBeVisible()
      expect(tracker.unexpected).toEqual([])
    })

    test('invites above the figures until it was looked at, then waits in the menu', async ({
      page,
    }) => {
      const tracker = await openPortal(page)
      await page.goto('/portal/me')
      const card = page.getByRole('link', { name: 'Year in review' })
      const figures = page.locator('.gc-kpis')
      await expect(card).toBeVisible()
      const [above, below] = [await card.boundingBox(), await figures.boundingBox()]
      expect(above.y + above.height).toBeLessThanOrEqual(below.y)

      await card.click()
      await expect(page.getByRole('dialog', { name: 'Your 2026 in figures' })).toBeVisible()
      const told = page.waitForResponse('**/api/portal/year-in-review/seen')
      await page.keyboard.press('End')
      await told
      await page.goto('/portal/me')
      await expect(figures).toBeVisible()
      await expect(card).toHaveCount(0)

      await page.getByRole('button', { name: 'Account menu' }).click()
      await page.getByRole('button', { name: 'Year in review' }).click()
      await expect(page.getByRole('dialog', { name: 'Your 2026 in figures' })).toBeVisible()
      expect(tracker.unexpected).toEqual([])
    })

    test('holds in its width, the longest titles included, with targets a finger can hit', async ({
      page,
    }) => {
      await openPortal(page, { language: 'fr' })
      await page.goto(SUMMARY)
      await expect(page.locator('.yv-title').first()).toBeVisible()

      expect(await stickingOut(page)).toEqual([])
      const bar = await page.locator('.pt-nav').boundingBox()
      const heading = await page.getByRole('heading', { level: 1 }).boundingBox()
      expect(heading.y).toBeGreaterThan(bar.y + bar.height)
      for (const target of await page.locator('.yr a').all()) {
        const box = await target.boundingBox()
        expect(Math.min(box.width, box.height)).toBeGreaterThanOrEqual(44)
      }
      const { violations } = await new AxeBuilder({ page }).include('main#main-content').analyze()
      expect(violations, JSON.stringify(violations, null, 2)).toEqual([])
    })
  })
}

test('leaves « Log out » within reach on a screen shorter than the menu', async ({ page }) => {
  await page.setViewportSize({ width: 667, height: 375 })
  await openPortal(page)
  await page.goto('/portal/me')
  await page.getByRole('button', { name: 'Account menu' }).click()

  const last = page.getByRole('button', { name: 'Log out' })
  await last.scrollIntoViewIfNeeded()
  await expect(last).toBeInViewport({ ratio: 0.98 })
})

test('counts nothing up for whoever asked for less motion', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await openPortal(page)
  await page.goto(SUMMARY)

  const time = page.locator('.yf-tile--time dd')
  await expect(time).toBeVisible()
  expect(await time.textContent()).toBe('12d 4h')
})

test('shows a member who never watched anything no figure, and no way in from their profile', async ({
  page,
}) => {
  await openPortal(page, { review: { years: [], year: null }, minutes: 0 })
  await page.goto('/portal/wrapped')
  await expect(page.getByText('your year starts here')).toBeVisible()
  await expect(page.locator('dl')).toHaveCount(0)

  await page.getByRole('link', { name: 'Back to my profile' }).click()
  await expect(page.locator('.gc-kpis')).toBeVisible()
  await expect(page.getByRole('link', { name: 'Year in review' })).toHaveCount(0)
})

test('tries again after a failure', async ({ page }) => {
  let answers = 0
  await mockAuthenticatedPortal(page, {
    profile: { ...DEFAULT_VIEWER_PROFILE, language: 'en' },
    extraOverrides: [
      {
        name: 'portal-year-in-review-flaky',
        match: url => url.pathname === '/api/portal/year-in-review',
        handler: route => (answers++ ? jsonResponse(YEAR) : jsonResponse({}, 500))(route),
      },
    ],
  })
  await page.goto(SUMMARY)
  await page.getByRole('alert').getByRole('button', { name: 'Retry' }).click()
  await expect(page.getByText('Your 2026 in figures')).toBeVisible()
})

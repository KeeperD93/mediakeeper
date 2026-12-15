// The Portal home must not jump while it fills.
//
// The banner is the big one: its height comes from the window alone (52vh on
// a phone, 94vh above 640px), so before this was fixed its arrival pushed the
// whole body down by its own height — 752px measured on a 1280x800 screen,
// 378px on a phone. The page now holds that place from the first frame, and
// holds nothing at all when the admin turned the banner off.

import { test, expect } from '@playwright/test'
import { DEFAULT_VIEWER_PROFILE, mockAuthenticatedPortal } from './_fixtures/portal-auth-mocks.js'
import { portalHomeHandlers } from './_fixtures/portal-home.js'

const bodyTop = page =>
  page.locator('.pt-home-body').evaluate(el => Math.round(el.getBoundingClientRect().top))

async function openHome(page, homeOptions = {}) {
  const heroTrendCount = homeOptions.heroTrendCount ?? 10
  await mockAuthenticatedPortal(page, {
    profile: { ...DEFAULT_VIEWER_PROFILE, language: 'fr' },
    // /auth/me carries the banner size, which is what lets the home decide
    // before any row answers whether to hold the place at all.
    ui: { show_requests_tab: false, hero_trend_count: heroTrendCount },
    extraOverrides: portalHomeHandlers({ ...homeOptions, heroTrendCount }),
  })
  await page.goto('/portal')
  await expect(page.locator('.pt-home-body')).toBeVisible()
}

test.describe('Portal home while it loads', () => {
  test('holds the banner place, so the rows below never move', async ({ page }) => {
    await openHome(page)

    // The first rows have landed, the banner has not (it answers at 1200ms).
    await expect(page.locator('.pt-carousel').first()).toBeVisible()
    expect(await page.locator('.pt-hero-content').count()).toBe(0)
    const before = await bodyTop(page)

    // The banner lands.
    await expect(page.locator('.pt-hero-content')).toBeVisible({ timeout: 10_000 })
    expect(await bodyTop(page)).toBe(before)

    // And the place it took was the banner's own, not a guess.
    const heroHeight = await page
      .locator('.pt-hero')
      .evaluate(el => Math.round(el.getBoundingClientRect().height))
    expect(before).toBeGreaterThanOrEqual(heroHeight - 1)
  })

  test('holds no place at all when the banner is turned off', async ({ page }) => {
    await openHome(page, { heroTrendCount: 0 })

    await expect(page.locator('.pt-carousel').first()).toBeVisible()
    expect(await page.locator('.pt-hero').count()).toBe(0)
    const before = await bodyTop(page)

    // Every source has answered by now; nothing was held and nothing moves.
    await expect(page.locator('.pt-carousel')).not.toHaveCount(0)
    await page.waitForTimeout(2000)
    expect(await page.locator('.pt-hero').count()).toBe(0)
    expect(await bodyTop(page)).toBe(before)
  })

  test('gives the place back when both banner sources come back empty', async ({ page }) => {
    await openHome(page, { emptyRows: true })

    // Held on spec while the sources are in flight...
    await expect(page.locator('.pt-hero')).toBeVisible()
    // ...and released once they have both answered with nothing.
    await expect(page.locator('.pt-hero')).toHaveCount(0, { timeout: 10_000 })
  })
})

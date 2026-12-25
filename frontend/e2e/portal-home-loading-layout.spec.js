// The Portal home must not jump while it fills.
//
// The banner is the big one: its height comes from the window alone (52vh on
// a phone, 94vh above 640px), so before this was fixed its arrival pushed the
// whole body down by its own height — 752px measured on a 1280x800 screen,
// 378px on a phone. The page now holds that place from the first frame, and
// holds nothing at all when the admin turned the banner off.
//
// Each row still in flight holds its own place too, so a reader who starts
// scrolling before the page is full is not chased down it.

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

  test('holds a waiting row exactly as tall as the row that replaces it', async ({ page }) => {
    await openHome(page)

    // One row still in flight, one that has landed: every standard row shares
    // the same shape, so the two heights must match. Guards the phone clamp
    // and the caption box SkeletonCard mirrors from MediaCard.
    const waiting = await page
      .locator('.pt-rowskel')
      .first()
      .evaluate(el => el.getBoundingClientRect().height)
    const real = await page
      .locator('.pt-carousel:not(.pt-rowskel)')
      .first()
      .evaluate(el => el.getBoundingClientRect().height)
    expect(Math.abs(real - waiting)).toBeLessThanOrEqual(2)
  })

  test('does not move under a reader who scrolls while it fills', async ({ page }) => {
    await page.addInitScript(() => {
      window.__shift = 0
      new PerformanceObserver(list => {
        for (const entry of list.getEntries()) {
          if (!entry.hadRecentInput) window.__shift += entry.value
        }
      }).observe({ type: 'layout-shift', buffered: true })
    })
    await openHome(page)

    // Reading starts before the page is full — the reported complaint. The
    // shifts here totalled 1.30 on a desktop and 1.71 on a phone, against
    // 0.25 for "poor"; nothing should move now.
    await page.evaluate(() =>
      window.scrollTo({ top: document.documentElement.clientHeight * 0.95 }),
    )
    // Every row has answered by now — the slowest sits on 1600ms. How many of
    // them are built depends on the window, since a row is only built when it
    // comes into view, so wait on the fill itself and count places held, not
    // rows: all nine must still be there, as a frame or as titles.
    await page.waitForTimeout(2500)
    await expect(page.locator('.pt-carousel')).toHaveCount(9)
    expect(await page.evaluate(() => window.__shift)).toBeLessThan(0.05)
  })

  test('builds a row only once it comes into view', async ({ page }) => {
    await openHome(page)

    // Every row has answered, and the ones far below the fold are still the
    // frames that hold their place: 220 cards are no longer built up front.
    await page.waitForTimeout(2500)
    const built = await page.locator('.pt-carousel:not(.pt-rowskel)').count()
    expect(built).toBeGreaterThan(0)
    expect(built).toBeLessThan(9)
    expect(await page.locator('.pt-rowskel').count()).toBeGreaterThan(0)

    // Reading down the page builds the rest. One screen at a time, the way a
    // reader goes: a jump straight to the bottom never takes the middle rows
    // past the viewport, and leaves them held — which is also correct.
    for (let screen = 1; screen <= 12; screen++) {
      await page.evaluate(n => window.scrollTo({ top: window.innerHeight * n }), screen)
      await page.waitForTimeout(100)
    }
    await expect(page.locator('.pt-carousel:not(.pt-rowskel)')).toHaveCount(9, {
      timeout: 10_000,
    })
    expect(await page.locator('.pt-rowskel').count()).toBe(0)
  })

  test('comes back as it was left, with nothing to wait for', async ({ page }) => {
    await openHome(page)
    await expect(page.locator('.pt-carousel:not(.pt-rowskel)').first()).toBeVisible()
    await page.waitForTimeout(2500)
    const rowsSeen = await page.locator('.pt-carousel:not(.pt-rowskel)').count()
    expect(rowsSeen).toBeGreaterThan(0)

    // Leave and come back inside the app, never a reload: a reload starts a
    // fresh tab, which keeps nothing and would prove nothing. A row title
    // routes to its category page, and going back returns without reloading.
    await page.locator('.pt-carousel-title--link').first().click()
    await expect(page.locator('.pt-home-body')).toHaveCount(0)
    // From here on no row gets an answer: those that show have waited for none.
    await page.route(/\/api\/portal\/(catalog|library|top20|featured)/, () => {})
    await page.goBack()
    await expect(page.locator('.pt-home-body')).toBeVisible()

    // At least as many rows as the reader left with: not one of them waits on
    // the server a second time. It can be more — with every row
    // already in hand, each one within reach is built at once, where the first
    // visit built them as their answers came. Rows still below the fold keep
    // their frame, as on any visit: they are built when they come up.
    await expect
      .poll(() => page.locator('.pt-carousel:not(.pt-rowskel)').count())
      .toBeGreaterThanOrEqual(rowsSeen)
  })

  test('gives the place back when both banner sources come back empty', async ({ page }) => {
    await openHome(page, { emptyRows: true })

    // Held on spec while the sources are in flight...
    await expect(page.locator('.pt-hero')).toBeVisible()
    // ...and released once they have both answered with nothing.
    await expect(page.locator('.pt-hero')).toHaveCount(0, { timeout: 10_000 })
  })
})

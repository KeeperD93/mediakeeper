// The tabs of the portal settings: one size for all of them, and choosing one moves neither
// the bar nor the page, whatever the tab holds. A centered page of the portal is as wide as
// its design says, not as its content. Fictional viewer, every API call mocked.

import { test, expect } from '@playwright/test'
import {
  DEFAULT_VIEWER_PROFILE,
  mockAuthenticatedPortal,
  portalSettingsHandlers,
} from './_fixtures/portal-auth-mocks.js'

const PRIVACY_TAB = { enabled: true, deletion_requested_at: null, pending_deletion_at: null }
const SIZES = [
  [320, 568, 2],
  [360, 640, 3],
  [375, 667, 3],
  [768, 1024, 7],
  [1024, 768, 4],
  [1366, 768, 7],
  [2560, 1325, 7],
]

const measure = page =>
  page.evaluate(() => {
    const box = el => {
      const { left, width } = el.getBoundingClientRect()
      return [left, width].map(Math.round)
    }
    const tabs = [...document.querySelectorAll('.pt-settings-tab')]
    const top = tabs[0].getBoundingClientRect().top
    return {
      places: [document.querySelector('.pt-settings-tabs'), ...tabs].map(box),
      widths: tabs.map(tab => tab.getBoundingClientRect().width),
      perLine: tabs.filter(tab => tab.getBoundingClientRect().top === top).length,
      cut: tabs.filter(tab => tab.scrollWidth > tab.clientWidth).map(tab => tab.textContent.trim()),
    }
  })

test.describe('The tabs of the settings', () => {
  test.skip(({ isMobile }) => isMobile, 'set sizes')

  for (const [width, height, perLine] of SIZES) {
    for (const language of ['fr', 'en']) {
      test(`keep their size and place at ${width}px (${language})`, async ({ page }) => {
        await page.emulateMedia({ reducedMotion: 'reduce' })
        await page.setViewportSize({ width, height })
        await mockAuthenticatedPortal(page, {
          profile: { ...DEFAULT_VIEWER_PROFILE, language },
          gdpr: PRIVACY_TAB,
          pageHandlers: portalSettingsHandlers(),
        })
        await page.goto('/portal/settings#identity')
        const tabs = page.locator('.pt-settings-tab')
        await expect(tabs).toHaveCount(7)
        const first = await measure(page)
        expect(first.perLine).toBe(perLine)
        expect(Math.max(...first.widths) - Math.min(...first.widths)).toBeLessThan(1)

        for (const tab of await tabs.all()) {
          await tab.click()
          await expect(tab).toHaveAttribute('aria-selected', 'true')
          const now = await measure(page)
          expect(now.places, await tab.textContent()).toEqual(first.places)
          expect(now.cut).toEqual([])
        }
      })
    }
  }

  for (const [path, wide] of [
    ['calendar', 900],
    ['parties', 900],
    ['u/7', 1200],
  ]) {
    test(`/portal/${path} is ${wide}px wide with next to nothing in it`, async ({ page }) => {
      await page.setViewportSize({ width: 1366, height: 768 })
      await mockAuthenticatedPortal(page)
      await page.route('**/api/portal/{profiles/7,events/**,calendar/**}', route =>
        route.fulfill({ json: path === 'u/7' ? { is_private: true } : { items: [] } }),
      )
      await page.goto(`/portal/${path}`)
      const root = page.locator('.pt-main > *').first()
      await expect(root).toBeVisible()
      await expect.poll(async () => (await root.boundingBox()).width).toBe(wide)
    })
  }
})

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
// The tabs on a line when there are seven, then six: « Privacy » is off on a new installation.
const SIZES = [
  [320, 568, 2, 2],
  [360, 640, 3, 3],
  [375, 667, 3, 3],
  [768, 1024, 7, 6],
  [1024, 768, 4, 6],
  [1180, 820, 4, 6],
  [1366, 768, 7, 6],
  [2560, 1325, 7, 6],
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

  for (const [width, height, seven, six] of SIZES) {
    for (const [language, count, perLine] of [
      ['fr', 7, seven],
      ['en', 7, seven],
      ['fr', 6, six],
    ]) {
      test(`${count} keep their size and place at ${width}px (${language})`, async ({ page }) => {
        await page.emulateMedia({ reducedMotion: 'reduce' })
        await page.setViewportSize({ width, height })
        await mockAuthenticatedPortal(page, {
          profile: { ...DEFAULT_VIEWER_PROFILE, language },
          gdpr: { ...PRIVACY_TAB, enabled: count === 7 },
          pageHandlers: portalSettingsHandlers(),
        })
        await page.goto('/portal/settings#identity')
        const tabs = page.locator('.pt-settings-tab')
        await expect(tabs).toHaveCount(count)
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

  test('do not move when the scrollbar comes and goes', async ({ playwright }, { project }) => {
    // The browser of the tests hides the scrollbars; the one on a computer gives them room.
    const { launchOptions, baseURL } = project.use
    const browser = await playwright.chromium.launch({
      ...launchOptions,
      ignoreDefaultArgs: ['--hide-scrollbars'],
    })
    try {
      const page = await browser.newPage({ baseURL, viewport: { width: 1440, height: 1400 } })
      await page.emulateMedia({ reducedMotion: 'reduce' })
      await mockAuthenticatedPortal(page, {
        gdpr: PRIVACY_TAB,
        pageHandlers: portalSettingsHandlers(),
      })
      await page.goto('/portal/settings#identity')
      const tabs = page.locator('.pt-settings-tab')
      await expect(tabs).toHaveCount(7)
      // Every tab fits this screen but the second one, made longer: how high each really is
      // depends on the fonts of the machine.
      const second = `.pt-settings-tabs:has(> :nth-child(2)[aria-selected='true']) + *`
      await page.addStyleTag({ content: `${second} { min-height: 2000px }` })
      const scrolls = new Set()
      const places = new Set()
      for (const tab of await tabs.all()) {
        await tab.click()
        await expect(tab).toHaveAttribute('aria-selected', 'true')
        const { scrollHeight, clientHeight } = await page.evaluate(() => {
          const root = document.documentElement
          return { scrollHeight: root.scrollHeight, clientHeight: root.clientHeight }
        })
        scrolls.add(scrollHeight > clientHeight)
        places.add((await page.locator('.pt-settings-tabs').boundingBox()).x)
      }
      expect([...scrolls].sort(), 'some tabs scroll and others do not').toEqual([false, true])
      expect([...places]).toHaveLength(1)
    } finally {
      await browser.close()
    }
  })

  test('break a name too wide for its tab rather than cut it', async ({ page }) => {
    await page.setViewportSize({ width: 360, height: 640 })
    await mockAuthenticatedPortal(page, { pageHandlers: portalSettingsHandlers() })
    await page.goto('/portal/settings#identity')
    await expect(page.locator('.pt-settings-tab')).toHaveCount(6)
    // As with the text of the phone set larger.
    await page.addStyleTag({ content: '.pt-settings-tab { font-size: 1.1rem !important }' })
    expect((await measure(page)).cut).toEqual([])
  })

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

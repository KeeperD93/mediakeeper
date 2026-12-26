// The bar holding « Save » in the portal settings, at the bottom of the screen: above the
// tab bar on a phone, iPhone's home indicator included, and at the very bottom elsewhere.
// The quick menu of every page floats at its level: it never covers « Save ».

import { test, expect } from '@playwright/test'
import { mockAuthenticatedPortal, portalSettingsHandlers } from './_fixtures/portal-auth-mocks.js'

const HOME_INDICATOR = 34

const places = page =>
  page.evaluate(() => {
    const box = selector => document.querySelector(selector).getBoundingClientRect()
    return {
      bar: box('.pt-settings-savebar').bottom,
      save: box('.pt-settings-savebar .pt-settings-btn--primary').right,
      menu: box('.pt-fab-main').left,
      tabs: box('.pt-bottom-nav').top, // 0 when the tab bar is not shown
      screen: window.innerHeight,
    }
  })

async function openSettings(page, { width, height, inset = 0 }) {
  await page.setViewportSize({ width, height })
  const browser = await page.context().newCDPSession(page)
  await browser.send('Emulation.setSafeAreaInsetsOverride', { insets: { bottom: inset } })
  await mockAuthenticatedPortal(page, { pageHandlers: portalSettingsHandlers() })
  await page.goto('/portal/settings#preferences') // the widest tab, the closest to the quick menu
  const bar = page.locator('.pt-settings-savebar')
  await expect(bar).toBeVisible()
  // It sticks to the bottom from the first tabs on; its entrance slides it into place.
  await page.locator('.pt-settings-tabs').evaluate(tabs => tabs.scrollIntoView({ block: 'center' }))
  await bar.evaluate(el => Promise.all(el.getAnimations().map(a => a.finished)))
}

test.describe('The save bar of the settings', () => {
  test.skip(({ isMobile }) => isMobile, 'set sizes')

  for (const inset of [0, HOME_INDICATOR]) {
    test(`sits on the tab bar of a phone, ${inset}px kept free below`, async ({ page }) => {
      await openSettings(page, { width: 375, height: 667, inset })
      const top = await places(page)
      expect(top.tabs).toBeGreaterThan(0)
      expect(top.bar).toBeLessThanOrEqual(top.tabs)
      expect(top.tabs - top.bar).toBeLessThan(16)
      expect(top.save).toBeLessThanOrEqual(top.menu)

      await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight))
      const end = await places(page)
      expect(end.bar).toBeLessThanOrEqual(end.tabs)
    })
  }

  for (const [width, height] of [
    [768, 1024],
    [1280, 800],
    [1366, 768],
  ]) {
    test(`stays at the bottom of the screen at ${width}px, « Save » clear`, async ({ page }) => {
      await openSettings(page, { width, height })
      const { bar, tabs, screen, save, menu } = await places(page)
      expect(tabs).toBe(0)
      expect(Math.abs(screen - bar)).toBeLessThan(1)
      expect(save).toBeLessThanOrEqual(menu)
    })
  }
})

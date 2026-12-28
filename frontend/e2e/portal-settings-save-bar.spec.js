// The bar holding « Save » in the portal settings, at the bottom of the screen: above the
// tab bar on a phone, iPhone's home indicator included, and at the very bottom elsewhere.
// The quick menu of every page floats at its level: it never covers « Save ».
// It is only there while something is to be saved.

import { test, expect } from '@playwright/test'
import { jsonResponse } from './_fixtures/api-mocks.js'
import {
  DEFAULT_VIEWER_PROFILE,
  mockAuthenticatedPortal,
  portalSettingsHandlers,
} from './_fixtures/portal-auth-mocks.js'

const HOME_INDICATOR = 34
// Out of sight, it must not stay over what it covered: its glow lasts 2.4 s.
const SOON = { timeout: 1500 }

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

// Its entrance is over. Asking for the animations misses the one that has not begun yet.
const settled = bar => expect(bar).not.toHaveClass(/-enter-/)

async function openSettings(page, { width, height, inset = 0 }) {
  await page.setViewportSize({ width, height })
  const browser = await page.context().newCDPSession(page)
  await browser.send('Emulation.setSafeAreaInsetsOverride', { insets: { bottom: inset } })
  await mockAuthenticatedPortal(page, { pageHandlers: portalSettingsHandlers() })
  await page.goto('/portal/settings#preferences') // the widest tab, the closest to the quick menu
  const bar = page.locator('.pt-settings-savebar')
  await page.getByText('Hide adult content').click()
  await expect(bar).toBeVisible()
  // It sticks to the bottom from the first tabs on; its entrance slides it into place.
  await page.locator('.pt-settings-tabs').evaluate(tabs => tabs.scrollIntoView({ block: 'center' }))
  await settled(bar)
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

test('comes with the first change, and leaves once it is undone or saved', async ({ page }) => {
  await mockAuthenticatedPortal(page, {
    pageHandlers: portalSettingsHandlers(),
    extraOverrides: [
      {
        name: 'save',
        match: (url, request) =>
          url.pathname === '/api/portal/profiles/me' && request?.method() === 'PUT',
        handler: route =>
          jsonResponse({ ...DEFAULT_VIEWER_PROFILE, ...route.request().postDataJSON() })(route),
      },
    ],
  })
  await page.goto('/portal/settings#identity')
  const bar = page.locator('.pt-settings-savebar')
  const bio = page.locator('.pt-settings-textarea')
  await expect(bio).toBeVisible()
  await expect(bar).toHaveCount(0)

  await bio.fill('A few words')
  await expect(bar).toContainText('Unsaved changes')
  await bar.getByRole('button', { name: 'Discard' }).click()
  await expect(bar).toHaveCount(0, SOON)
  await expect(bio).toHaveValue('')

  await bio.fill('Other words')
  await bar.getByRole('button', { name: 'Save' }).click()
  await expect(bar).toHaveCount(0, SOON)
  await expect(bio).toHaveValue('Other words')
})

test('looks like the bar of the tabs, and never covers what is being typed', async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 })
  await mockAuthenticatedPortal(page, { pageHandlers: portalSettingsHandlers() })
  await page.goto('/portal/settings#identity')
  const name = page.locator('#pt-set-username')
  await expect(name).toBeVisible()
  // The worst place to type from: the very bottom of the screen.
  await page.setViewportSize({ width: 1366, height: 420 })
  await name.evaluate(el =>
    window.scrollBy(0, el.getBoundingClientRect().bottom - window.innerHeight),
  )

  await name.pressSequentially('x')

  const bar = page.locator('.pt-settings-savebar')
  await expect(bar).toBeVisible()
  await settled(bar)
  const [field, over] = await Promise.all([name.boundingBox(), bar.boundingBox()])
  expect(field.y + field.height).toBeLessThanOrEqual(over.y)

  const look = selector =>
    page.locator(selector).evaluate(el => {
      const { backgroundColor, backgroundImage } = getComputedStyle(el)
      return { backgroundColor, backgroundImage }
    })
  expect(await look('.pt-settings-savebar')).toEqual(await look('.pt-settings-tabs'))
})

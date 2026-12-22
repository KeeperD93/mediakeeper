// What tells a member, the same list at its two places: the Notifications tab of the
// settings and the step of the first-login wizard. Folded families, 44 px lines, nothing
// wider than the screen. Fictional viewer, every API call mocked.

import { test, expect } from '@playwright/test'
import AxeBuilder from '@axe-core/playwright'
import { jsonResponse } from './_fixtures/api-mocks.js'
import {
  ADMIN_VIEWER_PROFILE,
  mockAuthenticatedPortal,
  portalSettingsHandlers,
} from './_fixtures/portal-auth-mocks.js'
import { NOTIFICATION_FAMILIES, notificationHandlers } from './_fixtures/portal-notifications.js'
import { openWizard } from './_fixtures/portal-wizard.js'

const SCREENS = [
  { name: 'a small phone', width: 375, height: 667 },
  { name: 'a laptop', width: 1366, height: 768 },
]
const PLACES = [
  {
    name: 'settings',
    open: async page => {
      const tracker = await mockAuthenticatedPortal(page, {
        profile: ADMIN_VIEWER_PROFILE,
        pageHandlers: [...portalSettingsHandlers(), ...notificationHandlers()],
      })
      await page.emulateMedia({ reducedMotion: 'reduce' })
      await page.goto('/portal/settings#notifications')
      return tracker
    },
    around: '.pt-settings-card',
  },
  {
    name: 'wizard',
    open: async page => {
      const tracker = await openWizard(page)
      const step = page.locator('.wz-step--notifications')
      for (let left = 10; left > 0 && !(await step.isVisible()); left -= 1) {
        const before = await page.locator('.wz-step').getAttribute('class')
        await page.locator('.wz-next').click()
        await expect(page.locator('.wz-step')).not.toHaveAttribute('class', before)
      }
      await expect(step).toBeVisible()
      return tracker
    },
    around: '.wz-in',
  },
]

for (const screen of SCREENS) {
  for (const place of PLACES) {
    test(`reads whole in the ${place.name} on ${screen.name}`, async ({ page }, testInfo) => {
      // The two sizes are set here: once is enough, on the browser of a computer.
      test.skip(testInfo.project.name !== 'chromium-desktop', 'sizes are set by the test')
      await page.setViewportSize({ width: screen.width, height: screen.height })
      const tracker = await place.open(page)

      const families = page.locator('.nch-toggle')
      await expect(families).toHaveCount(NOTIFICATION_FAMILIES.length)
      await expect(page.locator('.nch-line').first()).toBeHidden()
      for (const family of await families.all()) await family.click()

      // Every line, the longest included, inside its place and tall enough for a finger.
      const sizes = await page.evaluate(around => {
        const edge = document.querySelector(around).getBoundingClientRect()
        return [...document.querySelectorAll('.nch-toggle, .nch-line')].map(el => {
          const { left, right, height } = el.getBoundingClientRect()
          return {
            what: el.textContent.trim(),
            fits: left >= edge.left && right <= edge.right && el.scrollWidth <= el.clientWidth,
            height,
          }
        })
      }, place.around)
      const lines = NOTIFICATION_FAMILIES.flatMap(family => family.situations)
      expect(sizes).toHaveLength(NOTIFICATION_FAMILIES.length + lines.length)
      expect(sizes.filter(size => !size.fits)).toEqual([])
      expect(sizes.filter(size => size.height < 44)).toEqual([])

      const { violations } = await new AxeBuilder({ page }).include('.nch').analyze()
      expect(violations).toEqual([])
      expect(tracker.unexpected).toEqual([])
    })
  }
}

test('shows the page’s save bar only when another tab left something to save', async ({ page }) => {
  const tracker = await PLACES[0].open(page)
  const bar = page.locator('.pt-settings-savebar')
  await expect(page.locator('.nch-toggle').first()).toBeVisible()
  await expect(bar).toHaveCount(0)

  await page.getByRole('tab', { name: 'Preferences' }).click()
  await page.getByText('Hide adult content').click()
  await page.getByRole('tab', { name: 'Notifications' }).click()

  await expect(page.locator('.nch-toggle').first()).toBeVisible()
  await expect(bar).toContainText('Unsaved changes')
  expect(tracker.unexpected).toEqual([])
})

test('is worked from the keyboard, and saves each change', async ({ page, isMobile }) => {
  test.skip(isMobile, 'a keyboard')
  const saved = []
  await mockAuthenticatedPortal(page, {
    pageHandlers: [
      {
        name: 'save',
        match: (url, request) =>
          url.pathname === '/api/portal/notification-settings' && request?.method() === 'PATCH',
        handler: route => {
          saved.push(route.request().postDataJSON().situations)
          return jsonResponse({ families: NOTIFICATION_FAMILIES })(route)
        },
      },
      ...portalSettingsHandlers(),
      ...notificationHandlers(),
    ],
  })
  await page.goto('/portal/settings#notifications')
  const family = page.getByRole('button', { name: /^Your requests/ })
  await expect(family).toHaveAttribute('aria-expanded', 'false')

  await family.focus()
  await page.keyboard.press('Enter')
  await expect(family).toHaveAttribute('aria-expanded', 'true')
  await page.keyboard.press('Tab')
  const line = page.getByRole('checkbox', { name: 'Your request is approved' })
  await expect(line).toBeFocused()
  await page.keyboard.press('Space')

  await expect(line).not.toBeChecked()
  await expect(family).toContainText('3 of 4')
  await expect.poll(() => saved).toEqual([{ request_approved: false }])

  const locked = page.getByRole('checkbox', { name: /Sign-in from a new device\s+Always on/ })
  await page.getByRole('button', { name: /^Your account/ }).click()
  await expect(locked).toBeDisabled()
  await expect(locked).toBeChecked()
})

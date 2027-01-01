// When the phones of a member are told: the part of the Notifications tab under the list of
// situations, and nowhere in the first sign-in guide. Nothing wider than the screen, 44 px
// for a finger. Fictional viewer, every API call mocked.

import { test, expect } from '@playwright/test'
import AxeBuilder from '@axe-core/playwright'
import { mockAuthenticatedPortal, portalSettingsHandlers } from './_fixtures/portal-auth-mocks.js'
import { NOTIFICATION_TIMING, notificationHandlers } from './_fixtures/portal-notifications.js'
import { openWizard } from './_fixtures/portal-wizard.js'

const TIMING_URL = '/api/portal/notification-settings/timing'
const SCREENS = [
  { name: 'a small phone', width: 375, height: 667 },
  { name: 'a laptop', width: 1366, height: 768 },
]

/** The settings, over a server that keeps what it is sent. */
async function openSettings(page, stored = {}) {
  const saved = []
  let timing = { ...NOTIFICATION_TIMING, ...stored }
  const tracker = await mockAuthenticatedPortal(page, {
    pageHandlers: [
      {
        name: 'timing',
        match: url => url.pathname === TIMING_URL,
        handler: route => {
          if (route.request().method() === 'PATCH') {
            saved.push(route.request().postDataJSON())
            timing = { ...timing, ...saved.at(-1) }
          }
          return route.fulfill({ json: timing })
        },
      },
      ...portalSettingsHandlers(),
      ...notificationHandlers(),
    ],
  })
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await page.goto('/portal/settings#notifications')
  await expect(page.locator('.nti')).toBeVisible()
  return { tracker, saved }
}

for (const screen of SCREENS) {
  test(`reads whole on ${screen.name}, everything on`, async ({ page }, testInfo) => {
    // The two sizes are set here: once is enough, on the browser of a computer.
    test.skip(testInfo.project.name !== 'chromium-desktop', 'sizes are set by the test')
    await page.setViewportSize({ width: screen.width, height: screen.height })
    const { tracker } = await openSettings(page, {
      quiet_enabled: true,
      summary_enabled: true,
      summary_at: '06:30',
    })
    await expect(page.locator('.nti input[type="time"]')).toHaveCount(3)

    const sizes = await page.evaluate(() => {
      const edge = document.querySelector('.pt-settings-card').getBoundingClientRect()
      return [...document.querySelectorAll('.nti *')].map(el => {
        const { left, right, height } = el.getBoundingClientRect()
        return {
          what: el.className,
          target: el.matches('.pt-settings-toggle, .nti-input'),
          fits: left >= edge.left && right <= edge.right,
          height,
        }
      })
    })
    expect(sizes.filter(size => !size.fits)).toEqual([])
    expect(sizes.filter(size => size.target)).toHaveLength(5)
    expect(sizes.filter(size => size.target && size.height < 44)).toEqual([])
    // However long the text beside it.
    for (const box of await page.locator('.pt-settings-toggle input').all()) {
      expect((await box.boundingBox()).width).toBe(18)
    }
    const { scrollWidth, clientWidth } = await page.evaluate(() => {
      const root = document.documentElement
      return { scrollWidth: root.scrollWidth, clientWidth: root.clientWidth }
    })
    expect(scrollWidth, 'nothing spills sideways').toBeLessThanOrEqual(clientWidth)

    const { violations } = await new AxeBuilder({ page }).include('.nti').analyze()
    expect(violations).toEqual([])
    expect(tracker.unexpected).toEqual([])
  })
}

test('sits under the list of situations, and saves each change as it is made', async ({ page }) => {
  const { tracker, saved } = await openSettings(page)
  const list = await page.locator('.nch').boundingBox()
  const timing = await page.locator('.nti').boundingBox()
  expect(timing.y).toBeGreaterThan(list.y + list.height)

  const night = page.getByRole('group', { name: 'Do not disturb' })
  await night.getByRole('checkbox').check()
  await expect(night.getByLabel('From')).toHaveValue('23:00')
  await night.getByLabel('to', { exact: true }).fill('08:15')
  await page.getByRole('checkbox', { name: /^One summary a day/ }).check()

  await expect
    .poll(() => Object.assign({}, ...saved))
    .toEqual({ quiet_enabled: true, quiet_until: '08:15', summary_enabled: true })
  await expect(page.locator('.pt-settings-savebar')).toHaveCount(0)
  expect(tracker.unexpected).toEqual([])
})

test('is not asked at the first sign-in', async ({ page }) => {
  await openWizard(page)
  const step = page.locator('.wz-step--notifications')
  for (let left = 10; left > 0 && !(await step.isVisible()); left -= 1) {
    const before = await page.locator('.wz-step').getAttribute('class')
    await page.locator('.wz-next').click()
    await expect(page.locator('.wz-step')).not.toHaveAttribute('class', before)
  }

  await expect(step).toBeVisible()
  await expect(step.locator('.nch')).toBeVisible()
  await expect(page.locator('.nti')).toHaveCount(0)
})

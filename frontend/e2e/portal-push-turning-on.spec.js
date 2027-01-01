// Turning notifications on, on a phone, with a browser that takes its time: the button says
// so and takes no second press, a failure says whose it is and stays, and one browser is one
// device. In the settings and in the first-login wizard. The push service is a stand-in.

import { test, expect } from '@playwright/test'
import { jsonResponse } from './_fixtures/api-mocks.js'
import { mockAuthenticatedPortal, portalSettingsHandlers } from './_fixtures/portal-auth-mocks.js'
import { notificationHandlers } from './_fixtures/portal-notifications.js'
import { openWizard } from './_fixtures/portal-wizard.js'

// A real public key: the page turns it into bytes before it subscribes.
const KEY =
  'BKw0VvJ7VPC_0VrDhcGD3oGpj1w323Lfawax-WCtrC-iVbOveVX_GiGe4kG40aWonPWNQyPeBhVEBzBj0kCg5bw'

// The browser answers when the test tells it to, each time it is asked.
const slowPushService = () => {
  window.asked = []
  const box = () => {
    const endpoint = `https://push.example.net/push/${crypto.randomUUID()}`
    return { endpoint, toJSON: () => ({ endpoint, keys: { p256dh: 'k', auth: 'a' } }) }
  }
  PushManager.prototype.getSubscription = async () => null
  PushManager.prototype.subscribe = () =>
    new Promise((resolve, reject) => {
      window.asked.push({
        yes: () => resolve(box()),
        no: () => reject(new DOMException('push service error', 'AbortError')),
      })
    })
  Object.defineProperty(Notification, 'permission', { get: () => 'granted' })
  Notification.requestPermission = async () => 'granted'
}

const PLACES = [
  {
    name: 'settings',
    open: async page => {
      await mockAuthenticatedPortal(page, {
        pageHandlers: [...portalSettingsHandlers(), ...notificationHandlers()],
      })
      await page.goto('/portal/settings#notifications')
    },
    button: '.pn-actions button',
    around: '.pt-settings-card',
    on: '.pn-state--on',
    advice: 'Reload the page, then try again.',
  },
  {
    name: 'wizard',
    open: async page => {
      await openWizard(page)
      const step = page.locator('.wz-step--notifications')
      for (let left = 10; left > 0 && !(await step.isVisible()); left -= 1) {
        const before = await page.locator('.wz-step').getAttribute('class')
        await page.locator('.wz-next').click()
        await expect(page.locator('.wz-step')).not.toHaveAttribute('class', before)
      }
    },
    button: '.wz-ask',
    around: '.wz-in',
    on: '.wz-note--ok',
    advice: 'turn them on later in your Settings',
  },
]

for (const place of PLACES) {
  test(`waits for the browser, and says what failed, in the ${place.name}`, async ({ page }) => {
    await page.setViewportSize({ width: 375, height: 667 })
    await page.emulateMedia({ reducedMotion: 'reduce' })
    await page.addInitScript(slowPushService)
    await place.open(page)
    const held = []
    await page.route('**/api/portal/push/key', jsonResponse({ key: KEY, ready: true, mark: 'm' }))
    await page.route('**/api/portal/push/subscribe', route => {
      held.push(route.request().postDataJSON().endpoint)
      return jsonResponse({ ok: true })(route)
    })
    const button = page.locator(place.button)
    const asked = () => page.evaluate(() => window.asked.length)
    const answer = how => page.evaluate(which => window.asked.at(-1)[which](), how)

    await button.click()
    await expect(button).toHaveText('Turning on…')
    await expect(button).toBeDisabled()
    await expect(page.getByText('this can take half a minute')).toBeVisible()

    await expect.poll(asked).toBe(1)
    await answer('no')
    const reason = page.getByRole('alert').filter({ hasText: 'Your browser could not' })
    await expect(reason).toContainText(place.advice)
    const spills = await page.evaluate(
      around =>
        document.querySelector(around).scrollWidth - document.querySelector(around).clientWidth,
      place.around,
    )
    expect(spills).toBeLessThanOrEqual(0)

    // Two presses before the page could even show that it heard the first.
    await button.evaluate(el => {
      el.click()
      el.click()
    })
    await expect(reason).toBeHidden()
    await expect.poll(asked).toBe(2)
    await answer('yes')
    await expect(page.locator(place.on)).toBeVisible()
    expect(await asked()).toBe(2)
    expect(held).toHaveLength(1)
  })
}

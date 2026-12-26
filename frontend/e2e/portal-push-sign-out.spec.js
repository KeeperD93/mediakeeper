// Notifications on a shared device: a sign-out stops them, they start again by themselves
// for the account that left, another one turns them on itself, and a session that runs out
// stops nothing until another account signs in. Real pages and sign-ins; the push service and the portal are stand-ins.
// Fictional members.

import { test, expect } from '@playwright/test'
import { jsonResponse, mockApi } from './_fixtures/api-mocks.js'
import {
  DEFAULT_VIEWER_PROFILE,
  portalLayoutHandlers,
  portalSettingsHandlers,
  signInAnswer,
} from './_fixtures/portal-auth-mocks.js'
import { portalHomeHandlers } from './_fixtures/portal-home.js'
import { notificationHandlers } from './_fixtures/portal-notifications.js'

const MARKS = { Alice: 'q7Zt0dXc2kLw9sVb4nRm1A', Bob: 'u3Yh8eJf5gPa6oTi0cQx7B' }
// A real public key: the page turns it into bytes before it subscribes.
const KEY =
  'BKw0VvJ7VPC_0VrDhcGD3oGpj1w323Lfawax-WCtrC-iVbOveVX_GiGe4kG40aWonPWNQyPeBhVEBzBj0kCg5bw'

// The browser under test reaches no push service: its box is kept here, from page to page.
const fakePushService = () => {
  const KEPT = 'e2e-push-box'
  const box = endpoint => ({
    endpoint,
    toJSON: () => ({ endpoint, keys: { p256dh: 'k', auth: 'a' } }),
    unsubscribe: async () => {
      localStorage.removeItem(KEPT)
      return true
    },
  })
  PushManager.prototype.getSubscription = async () => {
    const endpoint = localStorage.getItem(KEPT)
    return endpoint ? box(endpoint) : null
  }
  PushManager.prototype.subscribe = async () => {
    localStorage.setItem(KEPT, `https://push.example.net/push/${crypto.randomUUID()}`)
    return PushManager.prototype.getSubscription()
  }
  Object.defineProperty(Notification, 'permission', { get: () => 'granted' })
  Notification.requestPermission = async () => 'granted'
}

/** A portal with its sign-ins and the boxes it holds: `served()` says who gets messages. */
async function portal(page) {
  await page.addInitScript(fakePushService)
  let member = null
  const boxes = new Map()
  const on = (pathname, answer) => ({
    name: pathname,
    match: url => url.pathname === pathname,
    handler: route => {
      const body = answer(route.request().postDataJSON() ?? {})
      return member || pathname === '/api/auth/portal-login'
        ? jsonResponse(body)(route)
        : jsonResponse({ detail: 'not_authenticated' }, 401)(route)
    },
  })
  const profile = () => ({ ...DEFAULT_VIEWER_PROFILE, display_name: member })
  await mockApi(page, {
    overrides: [
      on('/api/portal/auth/me', () => ({ profile: profile(), unread_news_count: 0 })),
      on('/api/auth/portal-login', ({ username }) => {
        member = username
        return signInAnswer(profile())
      }),
      {
        name: 'sign-out',
        match: url => url.pathname === '/api/auth/logout',
        handler: route => {
          const { endpoint } = route.request().postDataJSON()
          const mark = MARKS[boxes.get(endpoint)] ?? null
          boxes.delete(endpoint)
          member = null
          return jsonResponse({ success: true, mark })(route)
        },
      },
      on('/api/portal/push/key', () => ({ key: KEY, ready: true, mark: MARKS[member] })),
      on('/api/portal/push/held', ({ endpoint }) => ({ held: boxes.get(endpoint) === member })),
      on('/api/portal/push/release', ({ endpoint }) => {
        const holder = boxes.get(endpoint)
        if (!holder || holder === member) return { mark: null, key: KEY }
        boxes.delete(endpoint)
        return { mark: MARKS[holder], key: KEY }
      }),
      on('/api/portal/push/subscribe', ({ endpoint }) => {
        boxes.set(endpoint, member)
        return { ok: true }
      }),
      ...portalLayoutHandlers(),
      ...portalSettingsHandlers(),
      ...portalHomeHandlers({ emptyRows: true, instant: true }),
      ...notificationHandlers(),
    ],
  })

  const askToSignOut = async () => {
    await page.locator('.pt-avatar-trigger').click()
    await page.locator('.pt-avatar-pop-item--danger').click()
  }

  return {
    served: () => [...boxes.values()],
    signedIn: () => member,
    askToSignOut,
    expire: () => (member = null),
    signIn: async (name, { remember = true } = {}) => {
      await page.locator('.login-checkbox').setChecked(remember)
      await page.locator('input[autocomplete="username"]').fill(name)
      await page.locator('input[type="password"]').fill('not-a-real-password')
      await page.locator('button.login-submit').click()
      await expect(page.locator('.pt-avatar-trigger')).toBeVisible()
    },
    signOut: async () => {
      await askToSignOut()
      await page.waitForURL('**/login?logged_out=1')
    },
    openSettings: async () => {
      await page.goto('/portal/settings#notifications')
      return page.locator('.pn-state')
    },
  }
}

const ON = 'Notifications are on for this device.'
const OFF = 'Notifications are off for this device.'

test('stop when a member signs out, and start again for that member alone', async ({ page }) => {
  const device = await portal(page)
  await page.goto('/login?redirect=/portal')
  await device.signIn('Alice', { remember: false })
  const state = await device.openSettings()
  await expect(state).toHaveText(OFF)
  await page.getByRole('button', { name: 'Turn notifications on' }).click()
  await expect(state).toHaveText(ON)
  expect(device.served()).toEqual(['Alice'])

  await device.signOut()
  expect(device.served()).toEqual([])
  // With the box unticked, what stays in the browser says who it was to nobody.
  const kept = await page.evaluate(() => JSON.stringify({ ...localStorage }))
  expect(kept).toContain(MARKS.Alice)
  expect(kept).not.toMatch(/alice/i)

  await device.signIn('Bob')
  await expect(await device.openSettings()).toHaveText(OFF)
  expect(device.served()).toEqual([])
  await device.signOut()

  await device.signIn('Alice')
  await expect.poll(device.served).toEqual(['Alice'])
  await expect(await device.openSettings()).toHaveText(ON)
})

test('stop with the session, in the one request that outlives the page', async ({ page }) => {
  const device = await portal(page)
  await page.goto('/login?redirect=/portal')
  await device.signIn('Alice')
  const state = await device.openSettings()
  await page.getByRole('button', { name: 'Turn notifications on' }).click()
  await expect(state).toHaveText(ON)

  // Closed right after the click, a page sends no second request behind the first.
  const asked = page.waitForRequest(request => request.method() === 'POST')
  await device.askToSignOut()
  expect(new URL((await asked).url()).pathname).toBe('/api/auth/logout')

  await expect.poll(device.signedIn).toBeNull()
  expect(device.served()).toEqual([])
})

test('go on when a session runs out, until another member signs in', async ({ page }) => {
  const device = await portal(page)
  await page.goto('/login?redirect=/portal')
  await device.signIn('Alice')
  const state = await device.openSettings()
  await page.getByRole('button', { name: 'Turn notifications on' }).click()
  await expect(state).toHaveText(ON)

  device.expire()
  await page.goto('/portal/settings')
  await page.waitForURL('**/login?redirect=**')
  expect(device.served()).toEqual(['Alice'])

  await device.signIn('Bob')
  await expect.poll(device.served).toEqual([])
  await expect(await device.openSettings()).toHaveText(OFF)
  await page.getByRole('button', { name: 'Turn notifications on' }).click()
  await expect(state).toHaveText(ON)
  expect(device.served()).toEqual(['Bob'])

  // Nobody signed Alice out here: hers start again with her, in place of Bob's.
  device.expire()
  await page.goto('/portal/settings')
  await page.waitForURL('**/login?redirect=**')
  await device.signIn('Alice')
  await expect.poll(device.served).toEqual(['Alice'])
})

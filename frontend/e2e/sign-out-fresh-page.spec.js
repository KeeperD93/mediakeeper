// Signing out loads the sign-in page in full, on both sides: what the page kept for the
// account (its caches, its profile) goes with it, and the next one to sign in finds its
// own. Fictional accounts, every API call mocked.

import { test, expect } from '@playwright/test'
import { jsonResponse, mockApi } from './_fixtures/api-mocks.js'
import {
  DEFAULT_VIEWER_PROFILE,
  portalLayoutHandlers,
  portalListsHandlers,
} from './_fixtures/portal-auth-mocks.js'
import { portalHomeHandlers } from './_fixtures/portal-home.js'

const member = (id, name) => ({
  ...DEFAULT_VIEWER_PROFILE,
  id,
  user_id: id,
  username: name.toLowerCase(),
  display_name: name,
})
const ALICE = member(101, 'Alice')
const BOB = member(102, 'Bob')
const ADMIN = {
  scope: 'admin',
  id: 1,
  username: 'alice',
  role: 'admin',
  must_change_password: false,
}

const on = (pathname, handler) => ({
  name: pathname,
  match: url => url.pathname === pathname,
  handler,
})
const REFUSED = jsonResponse({ detail: 'not_authenticated' }, 401)

// A mark no full load survives.
const markPage = page => page.evaluate(() => (window.samePage = true))
const isSamePage = page => page.evaluate(() => window.samePage === true)

async function expectSignedOut(page) {
  await page.waitForURL('**/login?logged_out=1')
  await expect(page.locator('[data-test="login-logged-out"]')).toBeVisible()
  expect(await isSamePage(page)).toBe(false)
}

test('a member who signs in after another finds their own account', async ({ page }) => {
  let profile = ALICE
  const tracker = await mockApi(page, {
    overrides: [
      on('/api/portal/auth/me', route =>
        profile ? jsonResponse({ profile, unread_news_count: 0 })(route) : REFUSED(route),
      ),
      on('/api/auth/logout', route => {
        profile = null
        return jsonResponse({ success: true })(route)
      }),
      on('/api/auth/portal-login', route => {
        profile = BOB
        return jsonResponse({ scope: 'portal', profile })(route)
      }),
      ...portalLayoutHandlers(),
      ...portalListsHandlers(),
      ...portalHomeHandlers({ emptyRows: true, instant: true }),
    ],
  })
  await page.goto('/portal/lists')
  await page.locator('.pt-avatar-trigger').click()
  await expect(page.locator('.pt-avatar-pop-name')).toHaveText('Alice')
  await markPage(page)

  await page.locator('.pt-avatar-pop-item--danger').click()
  await expectSignedOut(page)

  await page.locator('input[autocomplete="username"]').fill('bob')
  await page.locator('input[type="password"]').fill('not-a-real-password')
  await page.locator('button.login-submit').click()
  await page.waitForURL('**/portal')
  await page.locator('.pt-avatar-trigger').click()
  await expect(page.locator('.pt-avatar-pop-name')).toHaveText('Bob')
  expect(tracker.unexpected).toEqual([])
})

test('a sign-out the server did not confirm is said, and works at the next try', async ({
  page,
}) => {
  let restarting = true
  let signedIn = true
  await mockApi(page, {
    overrides: [
      on('/api/portal/auth/me', route =>
        signedIn ? jsonResponse({ profile: ALICE, unread_news_count: 0 })(route) : REFUSED(route),
      ),
      on('/api/auth/logout', route => {
        if (restarting) return route.fulfill({ status: 502, contentType: 'text/html', body: '502' })
        signedIn = false
        return jsonResponse({ success: true })(route)
      }),
      ...portalLayoutHandlers(),
      ...portalListsHandlers(),
    ],
  })
  await page.goto('/portal/lists')
  await page.locator('.pt-avatar-trigger').click()
  await markPage(page)

  await page.locator('.pt-avatar-pop-item--danger').click()
  await expect(page.locator('.mk-toast-msg')).toHaveText(/has not confirmed the sign-out/)
  expect(await isSamePage(page)).toBe(true)
  await page.locator('.pt-avatar-trigger').click()
  await expect(page.locator('.pt-avatar-pop-name')).toHaveText('Alice')

  restarting = false
  await page.locator('.pt-avatar-pop-item--danger').click()
  await expectSignedOut(page)
})

test('an admin gets a fresh sign-in page too', async ({ page }) => {
  let signedIn = true
  await mockApi(page, {
    overrides: [
      on('/api/auth/me', route => (signedIn ? jsonResponse(ADMIN)(route) : REFUSED(route))),
      on('/api/auth/logout', route => {
        signedIn = false
        return jsonResponse({ success: true })(route)
      }),
      // The admin shell asks for a lot; none of it matters here.
      {
        name: 'anything else',
        match: url => signedIn && !['/api/health', '/api/auth/refresh'].includes(url.pathname),
        handler: jsonResponse({}),
      },
    ],
  })
  await page.goto('/changelog')
  await page.locator('.tb-user-btn').click()
  await markPage(page)

  await page.locator('.tb-user-dropdown').getByRole('button').last().click()
  await expectSignedOut(page)
})

// MediaKeeper updated while the sign-in page was open: the files that page would load are
// gone from the server. The sign-in goes through all the same, once, and the page asked
// for is loaded afresh. Fictional account, every API call mocked.

import { test, expect } from '@playwright/test'
import { jsonResponse, mockApi } from './_fixtures/api-mocks.js'
import {
  DEFAULT_VIEWER_PROFILE,
  portalLayoutHandlers,
  portalListsHandlers,
} from './_fixtures/portal-auth-mocks.js'

const on = (pathname, handler) => ({
  name: pathname,
  match: url => url.pathname === pathname,
  handler,
})

test('a member signs in at the first try from a page older than the update', async ({ page }) => {
  let signIns = 0
  const tracker = await mockApi(page, {
    overrides: [
      on('/api/auth/portal-login', route => {
        signIns += 1
        return jsonResponse({ scope: 'portal', profile: DEFAULT_VIEWER_PROFILE })(route)
      }),
      ...portalLayoutHandlers(),
      ...portalListsHandlers(),
    ],
  })
  await page.goto('/login?logged_out=1&redirect=/portal/lists')
  await page.locator('input[autocomplete="username"]').fill('e2e.viewer')
  await page.locator('input[type="password"]').fill('not-a-real-password')

  // The update: the open page's files are no longer served, a page loaded from now on
  // gets the new ones.
  let outdated = true
  let missing = 0
  await page.route('**/assets/**', route => {
    if (!outdated) return route.continue()
    missing += 1
    return route.fulfill({ status: 404, body: '' })
  })
  page.on('request', request => {
    if (request.isNavigationRequest()) outdated = false
  })

  await page.locator('button.login-submit').click()

  await page.waitForURL(url => url.pathname === '/portal/lists')
  await expect(page.locator('.pt-avatar-trigger')).toBeVisible()
  expect(missing).toBeGreaterThan(0)
  expect(signIns).toBe(1)
  expect(tracker.unexpected).toEqual([])
})

// The server restarts while a page is open: the page loads again where it is, and the
// session goes on. Fictional account, every API call mocked.

import { test, expect } from '@playwright/test'
import { jsonResponse, mockApi } from './_fixtures/api-mocks.js'
import {
  DEFAULT_VIEWER_PROFILE,
  portalLayoutHandlers,
  portalListsHandlers,
} from './_fixtures/portal-auth-mocks.js'

const ALICE = { ...DEFAULT_VIEWER_PROFILE, id: 101, user_id: 101, display_name: 'Alice' }
const on = (pathname, handler) => ({
  name: pathname,
  match: url => url.pathname === pathname,
  handler,
})

test('a page open during a restart loads again and stays signed in', async ({ page }) => {
  let bootId = 'before'
  let signedOut = false
  let asked = 0
  await mockApi(page, {
    overrides: [
      on('/api/health', route => {
        asked += 1
        return jsonResponse({ status: 'ok', boot_id: bootId })(route)
      }),
      on('/api/auth/logout', route => {
        signedOut = true
        return jsonResponse({ success: true })(route)
      }),
      on('/api/portal/auth/me', jsonResponse({ profile: ALICE, unread_news_count: 0 })),
      ...portalLayoutHandlers(),
      ...portalListsHandlers(),
    ],
  })
  await page.goto('/portal/lists')
  await expect(page.locator('.pt-avatar-trigger')).toBeVisible()
  await page.evaluate(() => (window.samePage = true)) // A mark no full load survives.
  await expect.poll(() => asked, { timeout: 15_000 }).toBeGreaterThan(0)

  bootId = 'after'

  await expect
    .poll(() => page.evaluate(() => window.samePage ?? false).catch(() => true), {
      timeout: 15_000,
    })
    .toBe(false)
  await expect(page).toHaveURL(/\/portal\/lists$/)
  await page.locator('.pt-avatar-trigger').click()
  await expect(page.locator('.pt-avatar-pop-name')).toHaveText('Alice')
  expect(signedOut).toBe(false)
})

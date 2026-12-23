// The portal goes into maintenance while a member has a page open: they wait on the page
// that says so, and get the portal back once it opens again. Fictional account, every API
// call mocked.

import { test, expect } from '@playwright/test'
import { jsonResponse, mockApi } from './_fixtures/api-mocks.js'
import {
  ADMIN_SIGN_IN_ANSWER,
  portalLayoutHandlers,
  portalListsHandlers,
} from './_fixtures/portal-auth-mocks.js'
import { portalHomeHandlers } from './_fixtures/portal-home.js'

// What a member keeps meanwhile, as on the server.
const STAYS_OPEN = ['/api/portal/maintenance', '/api/portal/auth/me']

test('an open page leaves for the waiting page, then comes back', async ({ page }) => {
  let closed = false
  await page.clock.install()
  await mockApi(page, {
    overrides: [
      {
        name: 'closed',
        match: url =>
          closed && url.pathname.startsWith('/api/portal/') && !STAYS_OPEN.includes(url.pathname),
        handler: jsonResponse({ detail: 'maintenance' }, 403),
      },
      {
        name: 'state',
        match: url => url.pathname === '/api/portal/maintenance',
        handler: route =>
          jsonResponse({ enabled: closed, text: closed ? 'Back at noon' : '' })(route),
      },
      ...portalLayoutHandlers(),
      ...portalListsHandlers(),
      ...portalHomeHandlers({ emptyRows: true, instant: true }),
    ],
  })
  await page.goto('/portal/lists')
  await expect(page.locator('.pt-avatar-trigger')).toBeVisible()

  closed = true
  await page.clock.fastForward(60_000) // The page asks for its counters by itself.
  await page.waitForURL('**/portal/maintenance')
  await expect(page.locator('.pmaint-text')).toHaveText('Back at noon')

  closed = false
  await page.clock.fastForward(31_000)
  await page.waitForURL(url => url.pathname === '/portal')
  await expect(page.locator('.pt-avatar-trigger')).toBeVisible()
})

test('an administrator the portal is not open to ends on the dashboard', async ({ page }) => {
  const refused = jsonResponse({ detail: 'login_blocked' }, 401)
  let loads = 0
  await mockApi(page, {
    overrides: [
      {
        name: 'the portal is closed to them',
        match: url =>
          ['/api/portal/auth/me', '/api/portal/admin/requests/enter'].includes(url.pathname),
        handler: refused,
      },
      {
        name: 'signed in to the administration',
        match: url => url.pathname === '/api/auth/me',
        handler: jsonResponse(ADMIN_SIGN_IN_ANSWER),
      },
      {
        name: 'anything else',
        match: url => url.pathname !== '/api/health',
        handler: jsonResponse({}),
      },
    ],
  })
  page.on('load', () => (loads += 1))

  await page.goto('/login?redirect=/portal')

  await page.waitForURL(url => url.pathname === '/')
  await expect(page.locator('.mk-app-shell')).toBeVisible()
  await page.goto('/portal')
  await page.waitForURL(url => url.pathname === '/')
  expect(loads).toBe(2)
})

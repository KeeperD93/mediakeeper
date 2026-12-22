// The server restarts while an admin moves from the dashboard to the portal: the way goes
// through the sign-in page, which waits inside the app since the server has no page to
// give, then carries on by itself. Fictional account, every API call mocked.

import { test, expect } from '@playwright/test'
import { jsonResponse, mockApi } from './_fixtures/api-mocks.js'
import {
  ADMIN_VIEWER_PROFILE,
  mockAuthenticatedPortal,
  portalLayoutHandlers,
  portalListsHandlers,
} from './_fixtures/portal-auth-mocks.js'
import { portalHomeHandlers } from './_fixtures/portal-home.js'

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

test('waits for a restarting server, then opens the page asked for', async ({ page }) => {
  let down = false
  let signedIn = false
  let portalOpen = false
  const badGateway = route => route.fulfill({ status: 502, contentType: 'text/html', body: '502' })
  await mockApi(page, {
    overrides: [
      { name: 'restarting', match: () => down, handler: badGateway },
      on('/api/auth/me', route => (signedIn ? jsonResponse(ADMIN)(route) : REFUSED(route))),
      on('/api/auth/portal-login', route => {
        signedIn = true
        return jsonResponse(ADMIN)(route)
      }),
      on('/api/portal/admin/requests/enter', route => {
        portalOpen = true
        return jsonResponse({ ok: true })(route)
      }),
      on('/api/portal/auth/me', route =>
        portalOpen
          ? jsonResponse({ profile: ADMIN_VIEWER_PROFILE, unread_news_count: 0 })(route)
          : REFUSED(route),
      ),
      ...portalLayoutHandlers(),
      ...portalHomeHandlers({ emptyRows: true, instant: true }),
      // The admin shell asks for a lot; none of it matters here.
      {
        name: 'anything else',
        match: url => signedIn && !['/api/health', '/api/auth/refresh'].includes(url.pathname),
        handler: jsonResponse({}),
      },
    ],
  })
  // The page itself is no better served than the API meanwhile.
  await page.route(
    url => !url.pathname.startsWith('/api/'),
    route => (down && route.request().isNavigationRequest() ? badGateway(route) : route.fallback()),
  )
  await page.goto('/login?redirect=/changelog')
  await page.locator('input[autocomplete="username"]').fill('alice')
  await page.locator('input[type="password"]').fill('not-a-real-password')
  await page.locator('button.login-submit').click()
  await page.waitForURL(url => url.pathname === '/changelog')

  down = true
  await page.evaluate(() => {
    history.pushState({}, '', '/portal')
    dispatchEvent(new PopStateEvent('popstate', { state: {} }))
  })
  await expect(page.locator('.login-waiting')).toBeVisible()
  await expect(page.locator('.login-card')).toHaveCount(0)

  down = false
  await page.waitForURL(url => url.pathname === '/portal')
  await expect(page.locator('.pt-avatar-trigger')).toBeVisible()
})

test('keeps that page at hand although this browser never showed it', async ({ page }) => {
  await mockAuthenticatedPortal(page, { pageHandlers: portalListsHandlers() })
  const signInPage = page.waitForResponse(/\/assets\/LoginView-[^/]+\.js$/)

  await page.goto('/portal/lists')
  await expect(page.locator('.pt-avatar-trigger')).toBeVisible()

  expect((await signInPage).ok()).toBe(true)
  expect(new URL(page.url()).pathname).toBe('/portal/lists')
})

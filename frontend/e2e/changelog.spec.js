// The changelog in a real browser: the window after an update keeps its size and scrolls
// inside, the pages keep their menu in sight, and nothing is wider than the screen.
// Fictional versions, every API call mocked.

import { test, expect } from '@playwright/test'
import AxeBuilder from '@axe-core/playwright'
import { jsonResponse, mockApi } from './_fixtures/api-mocks.js'
import { ADMIN_SIGN_IN_ANSWER, mockAuthenticatedPortal } from './_fixtures/portal-auth-mocks.js'

// Whole in sight: a scroll stops within a pixel, not on it.
const WHOLE = { ratio: 0.98 }

const lines = (page, count) => Array.from({ length: count }, (_, n) => `${page} — line ${n + 1}`)
const VERSIONS = Array.from({ length: 24 }, (_, n) => ({
  version: `1.${24 - n}.0`,
  date: `2026-01-${String(24 - n).padStart(2, '0')}`,
  admin: {
    Action: lines('Users', 7),
    Added: lines('Statistics', 12),
    Fixed: [...lines('Scheduler', 30), ...lines('Subtitles', 9)],
  },
  portal: { Added: lines('Home', 4) },
}))

async function openAdmin(page, path, { isNew = false } = {}) {
  await page.addInitScript(() => window.localStorage.setItem('mediakeeper_locale', 'en'))
  await page.emulateMedia({ reducedMotion: 'reduce' })
  const answer = (pathname, body) => ({
    name: pathname,
    match: url => url.pathname === pathname,
    handler: jsonResponse(body),
  })
  await mockApi(page, {
    overrides: [
      answer('/api/auth/me', ADMIN_SIGN_IN_ANSWER),
      answer('/api/portal/auth/me', ADMIN_SIGN_IN_ANSWER),
      answer('/api/changelog/combined/check', {
        has_any_new: isNew,
        app_version: '1.24.0',
        portal_version: '1.24.0',
      }),
      answer('/api/changelog/combined/seen', { app_version: '1.24.0', portal_version: '1.24.0' }),
      answer('/api/changelog/combined', { versions: VERSIONS }),
      { name: 'backoffice-shell', match: () => true, handler: jsonResponse({ items: [] }) },
    ],
  })
  await page.goto(path)
}
const overflow = page =>
  page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
const seriousOf = async (page, root) => {
  const { violations } = await new AxeBuilder({ page }).include(root).analyze()
  return violations.filter(one => ['serious', 'critical'].includes(one.impact)).map(one => one.id)
}

test('the window after an update shows all there is to do, and stays within the screen', async ({
  page,
}) => {
  await openAdmin(page, '/changelog', { isNew: true })
  const dialog = page.getByRole('dialog', { name: 'Version 1.24.0' })
  await expect(dialog.locator('.clg-todo li')).toHaveCount(7)
  expect(await seriousOf(page, '[role=dialog]')).toEqual([])

  await dialog.locator('.clg-topic').filter({ hasText: 'System' }).click()
  await expect(dialog.locator('.clg-lines li')).toHaveCount(30)
  const close = dialog.locator('.wn-foot').getByRole('button', { name: 'Close' })
  await expect(close).toBeInViewport(WHOLE)
  const last = dialog.locator('.clg-lines li').last()
  await last.scrollIntoViewIfNeeded()
  await expect(last).toBeInViewport(WHOLE)
  // The foot does not cover the last line.
  const [line, foot] = [await last.boundingBox(), await dialog.locator('.wn-foot').boundingBox()]
  expect(line.y + line.height).toBeLessThanOrEqual(foot.y + 1)

  await page.keyboard.press('Escape')
  await expect(dialog).toBeHidden()
})

test('the page keeps the version picked, and the menu, in sight', async ({ page }) => {
  await openAdmin(page, '/changelog')
  await expect(page.locator('h1')).toHaveText(/Version 1\.24\.0/)
  expect(await overflow(page)).toBeLessThanOrEqual(0)
  expect(await seriousOf(page, '.clg-page')).toEqual([])

  const versions = page.getByRole('radio')
  await versions.first().focus()
  await page.keyboard.press('End')
  await expect(versions.last()).toBeFocused()
  await expect(versions.last()).toBeInViewport(WHOLE)
  await expect(page.locator('h1')).toHaveText(/Version 1\.1\.0/)

  const menu = page.locator('.clg-topic').filter({ hasText: 'All' })
  await menu.click()
  await page.locator('.clg-lines li').last().scrollIntoViewIfNeeded()
  await expect(menu).toBeInViewport(WHOLE)

  // Another topic is read from its first line, however far down the page was.
  await page.locator('.clg-topic').filter({ hasText: 'System' }).click()
  await expect(page.locator('.clg-lines li')).toHaveCount(30)
  const [title, bar] = [page.locator('.clg-list-title'), page.locator('.clg-menu')]
  await expect(title).toBeInViewport(WHOLE)
  const [text, stuck] = [await title.boundingBox(), await bar.boundingBox()]
  const isBeside = stuck.x + stuck.width <= text.x
  expect(text.y).toBeGreaterThanOrEqual(isBeside ? 0 : stuck.y + stuck.height)

  // The filter goes away with its button: the keyboard stays in the list.
  await page.locator('.clg-count').first().click()
  await page.getByRole('button', { name: 'Remove the filter: New' }).press('Enter')
  await expect(page.locator('.clg-list')).toBeFocused()
})

test('a member reads the portal alone, under its bar', async ({ page }) => {
  await page.addInitScript(() => window.localStorage.setItem('mediakeeper_locale', 'en'))
  await mockAuthenticatedPortal(page, {
    pageHandlers: [
      {
        name: 'portal-changelog',
        match: url => url.pathname === '/api/portal/changelog/',
        handler: jsonResponse({
          current_version: '1.24.0',
          versions: [
            {
              version: '1.24.0',
              date: '2026-01-24',
              categories: { Fixed: [...lines('Home', 30), ...lines('Trophies', 30)] },
            },
          ],
        }),
      },
      {
        name: 'portal-changelog-seen',
        match: url => url.pathname === '/api/portal/changelog/seen',
        handler: jsonResponse({}),
      },
    ],
  })
  await page.goto('/portal/changelog')
  await expect(page.locator('h1')).toHaveText(/Version 1\.24\.0/)
  await expect(page.locator('.clg-side')).toHaveCount(0)
  expect(await overflow(page)).toBeLessThanOrEqual(0)

  await page.locator('.clg-lines li').last().scrollIntoViewIfNeeded()
  const menu = page.locator('.clg-topic').first()
  const [bar, first] = [await page.locator('.pt-nav').boundingBox(), await menu.boundingBox()]
  expect(first.y).toBeGreaterThanOrEqual(bar.y + bar.height - 1)
})

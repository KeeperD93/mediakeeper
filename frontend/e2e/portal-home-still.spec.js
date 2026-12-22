// The home behind an open window: its endless animations and its turning banners stop, so
// a blurred backdrop has nothing to blur again, then go on once the window is closed.

import { test, expect } from '@playwright/test'
import { jsonResponse } from './_fixtures/api-mocks.js'
import { mockAuthenticatedPortal } from './_fixtures/portal-auth-mocks.js'
import { portalHomeHandlers } from './_fixtures/portal-home.js'

// Names of the endless animations running in the page, the windows left out.
const running = page =>
  page.evaluate(() =>
    document
      .getAnimations()
      .filter(a => a.playState === 'running' && a.effect.target.closest('.pt-layout'))
      .filter(a => a.effect.getComputedTiming().iterations === Infinity)
      .map(a => a.animationName),
  )

// The strip that announces the next movie nights slides across every page, above the layout.
const strip = page =>
  page.evaluate(
    () => document.getAnimations().find(a => a.effect.target.matches('.pt-evb-content'))?.playState,
  )
const EVENING = {
  id: 1,
  title: 'Test Movie Night',
  kind: 'public',
  status: 'scheduled',
  scheduled_at: new Date(Date.now() + 86_400_000).toISOString(),
  tmdb_ids: [],
  invitations: [{ id: 1, user_id: 101, username: 'Alice', status: 'accepted' }],
}

test('nothing turns on the home while a window is open over it', async ({ page }) => {
  await page.clock.install()
  await mockAuthenticatedPortal(page, {
    pageHandlers: [
      ...portalHomeHandlers({ instant: true }),
      {
        name: 'room-capacity',
        match: url => url.pathname === '/api/portal/events/rooms/capacity-bounds',
        handler: jsonResponse({ min: 5, max: 20, step: 5 }),
      },
      {
        name: 'one-evening',
        match: url => url.pathname === '/api/portal/events/rooms',
        handler: jsonResponse({ items: [EVENING] }),
      },
    ],
  })
  await page.goto('/portal')
  const banner = page
    .locator('.pt-hero')
    .getByText(/^Featured \d+$/)
    .first()
  await expect(banner).toHaveText('Featured 1')
  expect(await running(page)).not.toEqual([])
  await expect.poll(() => strip(page)).toBe('running')

  await page.locator('.pt-fab-main').click()
  await page.locator('.pt-fab-btn').last().click()
  const dialog = page.getByRole('dialog')
  await expect(dialog).toBeVisible()
  expect(await running(page)).toEqual([])
  expect(await strip(page)).toBe('paused')
  await page.clock.runFor(35_000)
  await expect(banner).toHaveText('Featured 1')
  await expect(page.locator('.pt-evb')).toContainText('Test Movie Night')

  await page.keyboard.press('Escape')
  await expect(dialog).toHaveCount(0)
  expect(await running(page)).not.toEqual([])
  expect(await strip(page)).toBe('running')
  await page.clock.runFor(11_000)
  await expect(banner).toHaveText('Featured 2')
})

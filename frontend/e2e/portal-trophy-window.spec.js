// The « Trophy unlocked! » window on the real pages of the portal: where it stands on a phone
// and on a laptop, what it waits for, and the trophy it opens. Fictional viewer, API mocked.

import { test, expect } from '@playwright/test'
import AxeBuilder from '@axe-core/playwright'
import { jsonResponse } from './_fixtures/api-mocks.js'
import {
  mockAuthenticatedPortal,
  portalListsHandlers,
  portalSettingsHandlers,
} from './_fixtures/portal-auth-mocks.js'
import { DIGEST } from './_fixtures/portal-daily-digest.js'
import { portalHomeHandlers } from './_fixtures/portal-home.js'

const SCREENS = [
  { name: 'a small phone', width: 375, height: 667 },
  { name: 'a laptop', width: 1366, height: 768 },
]
const trophy = (tier, status, more = {}) => ({
  id: `movie_buff_${tier}`,
  name_key: 'portal.achievements.movieBuff',
  description_key: 'portal.achievements.movieBuff_desc',
  icon: 'Film',
  tier,
  tier_name: 'bronze',
  category: 'watching',
  xp_reward: 10 * tier,
  threshold: 10,
  progress: status === 'unlocked' ? 10 : 4,
  status,
  rarity: 'common',
  stars: tier,
  sort_order: tier,
  required: true,
  unlocked_at: status === 'unlocked' ? '2026-01-01T12:00:00Z' : null,
  ...more,
})
const WALL = [trophy(1, 'unlocked'), trophy(2, 'unlocked'), trophy(3, 'progress')]

const won = n =>
  Array.from({ length: n }, (_, i) => ({
    id: `movie_buff_${i + 1}`,
    name_key: 'portal.achievements.movieBuff',
    icon: 'Film',
    xp_reward: 10 * (i + 1),
  }))

/** A server that still has `n` trophies to show, and forgets each one a page takes. */
function trophyServer(n) {
  let due = won(n)
  const at = (name, pathname, answer) => ({
    name,
    match: url => url.pathname === pathname,
    handler: route => jsonResponse(answer(route.request()))(route),
  })
  return {
    due: () => due.length,
    win: count => {
      due = won(count)
    },
    handlers: [
      at('count', '/api/portal/notifications/count', () => ({ unread: n, unlocks: due.length })),
      at('unlocks', '/api/portal/achievements/unlocks', () => ({ items: due })),
      at('shown', '/api/portal/achievements/unlocks/shown', request => {
        const ids = request.postDataJSON().achievement_ids
        due = due.filter(one => !ids.includes(one.id))
        return { shown: ids }
      }),
      at('wall', '/api/portal/achievements/me', () => ({ items: WALL })),
    ],
  }
}

async function visit(page, address, n, options = {}) {
  const server = trophyServer(n)
  const tracker = await mockAuthenticatedPortal(page, {
    pageHandlers: [
      ...server.handlers,
      ...(options.pageHandlers || []),
      ...portalSettingsHandlers(),
      ...portalListsHandlers(),
      ...portalHomeHandlers({ instant: true }),
    ],
  })
  await page.goto(address)
  return { server, tracker }
}
const card = page => page.locator('.tw-card')

test.describe('the « Trophy unlocked! » window', () => {
  // The two sizes are set here: once is enough, on the browser of a computer.
  test.beforeEach(({ page: _page }, testInfo) => {
    test.skip(testInfo.project.name !== 'chromium-desktop', 'sizes are set by the test')
  })

  for (const { name, ...size } of SCREENS) {
    test(`stands whole under the top bar of ${name}`, async ({ page }) => {
      await page.setViewportSize(size)
      const { tracker } = await visit(page, '/portal/lists', 1)
      await expect(card(page)).toBeVisible()
      await page.waitForFunction(
        () => document.querySelector('.tw-card')?.getAnimations().length === 0,
      )

      const box = await card(page).boundingBox()
      const bar = await page.locator('.pt-nav').boundingBox()
      expect(box.y).toBeGreaterThanOrEqual(bar.y + bar.height)
      expect(box.x).toBeGreaterThanOrEqual(12)
      expect(box.x + box.width).toBeLessThanOrEqual(size.width - 12)
      expect(Math.abs(box.x + box.width / 2 - size.width / 2)).toBeLessThan(1)
      for (const button of await card(page).getByRole('button').all()) {
        const { width, height } = await button.boundingBox()
        expect(Math.min(width, height)).toBeGreaterThanOrEqual(44)
      }

      const { violations } = await new AxeBuilder({ page }).include('.tw').analyze()
      expect(violations).toEqual([])
      expect(tracker.unexpected).toEqual([])
    })
  }

  for (const [what, opener] of [
    ['search', '.pt-nav-search-trigger'],
    ['menu of the avatar', '.pt-avatar-trigger'],
  ]) {
    test(`waits for the ${what} of a phone, which would hide it`, async ({ page }) => {
      await page.setViewportSize(SCREENS[0])
      await page.clock.install()
      const { server } = await visit(page, '/portal/lists', 0)
      await page.locator(opener).click()
      server.win(1)
      const counted = page.waitForResponse('**/api/portal/notifications/count')
      await page.clock.runFor(31_000)
      await counted
      await page.waitForTimeout(1500)
      expect(server.due()).toBe(1)

      await page.locator(opener).click()
      await expect(card(page)).toBeVisible()
    })
  }

  test('opens the trophy it shows, on the profile, tier won included', async ({ page }) => {
    const { server } = await visit(page, '/portal/lists', 2)
    await card(page)
      .getByRole('button', { name: /Trophy unlocked!/ })
      .click()

    await expect(page).toHaveURL(/\/portal\/me$/)
    const wall = page.getByRole('dialog', { name: 'Trophies' })
    await expect(wall.locator('[data-trophy-id="movie_buff_1"]')).toBeInViewport()
    // The second one waits for the wall to close.
    await page.waitForTimeout(1500)
    await expect(card(page)).toHaveCount(0)
    expect(server.due()).toBe(1)

    await page.keyboard.press('Escape')
    await expect(wall).toHaveCount(0)
    await expect(card(page)).toContainText('+20 XP')
  })

  test('counts the others past three, then leaves the page alone', async ({ page }) => {
    await page.clock.install()
    await visit(page, '/portal/lists', 40)
    for (const xp of [10, 20, 30]) {
      await page.clock.runFor(1000)
      await expect(card(page)).toContainText(`+${xp} XP`)
      await page.clock.runFor(5500)
    }
    await page.clock.runFor(1000)
    await expect(card(page)).toContainText('and 37 other trophies')
    await page.clock.runFor(6000)
    await expect(card(page)).toHaveCount(0)
    await page.clock.runFor(60_000)
    await expect(card(page)).toHaveCount(0)
  })

  test('comes after the digest of the day, however late it opens', async ({ page }) => {
    const slowDigest = {
      name: 'slow-digest',
      match: url => url.pathname === '/api/portal/daily-digest',
      handler: async route => {
        await new Promise(resolve => setTimeout(resolve, 2500))
        return jsonResponse({ dismissed: false, compact: true, digest: DIGEST })(route)
      },
    }
    const dismissed = {
      name: 'digest-dismissed',
      match: url => url.pathname === '/api/portal/daily-digest/dismiss',
      handler: jsonResponse({ success: true }),
    }
    const { server } = await visit(page, '/portal/lists', 1, {
      pageHandlers: [slowDigest, dismissed],
    })
    const digest = page.locator('.dd-panel')
    await expect(digest).toBeVisible()
    await page.waitForTimeout(1500)
    // Neither before the digest nor over it: still to show.
    expect(server.due()).toBe(1)

    await digest.getByRole('button', { name: 'Close' }).click()
    await expect(card(page)).toBeVisible()
  })

  test('neither moves nor throws confetti when the device asks for less motion', async ({
    page,
  }) => {
    await page.emulateMedia({ reducedMotion: 'reduce' })
    await visit(page, '/portal/lists', 1)
    await expect(card(page)).toBeVisible()
    expect(
      await page.evaluate(
        () => document.getAnimations().filter(one => one.effect.target.closest('.tw')).length,
      ),
    ).toBe(0)
    await expect(page.locator('.tw-confetti')).toBeHidden()
  })
})

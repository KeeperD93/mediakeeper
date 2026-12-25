// The wall of all the trophies with a keyboard and for a screen reader: each category, each
// trophy and its pin are buttons of their own. Fictional viewer, API mocked.

import { test, expect } from '@playwright/test'
import AxeBuilder from '@axe-core/playwright'
import { jsonResponse } from './_fixtures/api-mocks.js'
import { mockAuthenticatedPortal, portalSettingsHandlers } from './_fixtures/portal-auth-mocks.js'

const trophy = (id, name, tier, status) => ({
  id,
  name_key: `portal.achievements.${name}`,
  description_key: `portal.achievements.${name}_desc`,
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
})

async function openWall(page) {
  await mockAuthenticatedPortal(page, {
    pageHandlers: portalSettingsHandlers(),
    extraOverrides: [
      {
        name: 'wall',
        match: url => url.pathname === '/api/portal/achievements/me',
        handler: jsonResponse({
          items: [
            trophy('movie_buff_1', 'movieBuff', 1, 'unlocked'),
            trophy('all_nighter_1', 'allNighter', 1, 'progress'),
          ],
        }),
      },
    ],
  })
  await page.goto('/portal/me')
  await page.locator('.gc-trophy-see-all').first().click()
  const wall = page.getByRole('dialog', { name: 'Trophies' })
  await expect(wall.locator('.ta-row')).toHaveCount(2)
  return wall
}

test('the wall is announced without a button in another', async ({ page }) => {
  const wall = await openWall(page)
  const { violations } = await new AxeBuilder({ page }).include('.ta-overlay').analyze()
  expect(violations).toEqual([])
  await expect(wall.getByRole('heading', { level: 3 })).toHaveCount(2)
})

test('a trophy unfolds and is pinned from the keyboard', async ({ page }) => {
  const wall = await openWall(page)
  const [name] = await wall.locator('.ta-row').first().getByRole('button').all()
  await name.focus()
  await page.keyboard.press('Enter')
  await expect(name).toHaveAttribute('aria-expanded', 'true')

  await page.keyboard.press('Tab')
  await expect(wall.getByRole('button', { name: 'Pin to profile' })).toBeFocused()
})

test('a category is chosen from the keyboard', async ({ page }) => {
  const wall = await openWall(page)
  const secrets = wall.getByRole('button', { name: /^Secrets/ })
  await secrets.focus()
  await page.keyboard.press('Space')
  await expect(secrets).toHaveAttribute('aria-pressed', 'true')
  await expect(wall.locator('.ta-row')).toHaveCount(0)
})

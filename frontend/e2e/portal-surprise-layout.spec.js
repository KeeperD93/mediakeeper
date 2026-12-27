// The Surprise window: every card of the draw on the screen, whatever their number,
// and the tabs and the button with them.

import { test, expect } from '@playwright/test'
import AxeBuilder from '@axe-core/playwright'
import { jsonResponse } from './_fixtures/api-mocks.js'
import {
  DEFAULT_VIEWER_PROFILE,
  mockAuthenticatedPortal,
  portalTicketsHandlers,
} from './_fixtures/portal-auth-mocks.js'

const film = number => ({
  id: number,
  tmdb_id: number,
  title: `Test Movie ${number}`,
  media_type: 'movie',
})

async function openSurprise(page, count) {
  await mockAuthenticatedPortal(page, {
    profile: { ...DEFAULT_VIEWER_PROFILE },
    pageHandlers: portalTicketsHandlers(),
    extraOverrides: [
      {
        name: 'surprise',
        match: url => url.pathname === '/api/portal/library/surprise',
        handler: jsonResponse({ items: Array.from({ length: count }, (_, n) => film(n + 1)) }),
      },
    ],
  })
  await page.goto('/portal/tickets')
  await page.locator('.pt-fab-main').click()
  await page.getByRole('button', { name: 'Surprise me!' }).click()
  await expect(page.locator('.so')).toBeVisible()
}

for (const [width, height] of [
  [320, 568],
  [375, 667],
  [393, 851],
  [844, 390],
  [1366, 768],
]) {
  test.describe(`The Surprise window, ${width} by ${height}`, () => {
    test.skip(({ isMobile }) => isMobile, 'the size is set here')
    test.use({ viewport: { width, height } })

    // 47 cards only have full rows in one column.
    for (const count of [50, 47]) {
      test(`shows ${count} cards whole`, async ({ page }) => {
        await openSurprise(page, count)
        await expect(page.locator('.so-cell')).toHaveCount(count)

        const out = await page.evaluate(() => {
          const wrap = document.querySelector('.so-grid-wrap').getBoundingClientRect()
          return [...document.querySelectorAll('.so-cell')].filter(cell => {
            const box = cell.getBoundingClientRect()
            return (
              box.top < wrap.top - 1 ||
              box.bottom > wrap.bottom + 1 ||
              box.left < wrap.left - 1 ||
              box.right > wrap.right + 1
            )
          }).length
        })
        expect(out).toBe(0)
        // The glow of the chosen card spills over its edges: nothing cuts it before the window does.
        const cutters = await page.evaluate(() => {
          const between = []
          let box = document.querySelector('.so-cell').parentElement
          for (; !box.matches('.so'); box = box.parentElement)
            if (getComputedStyle(box).overflow !== 'visible') between.push(box.className)
          return between
        })
        expect(cutters).toEqual([])
        for (const part of ['.so-tab >> nth=0', '.so-tab >> nth=4', '.so-roll'])
          await expect(page.locator(part)).toBeInViewport({ ratio: 1 })
      })
    }
  })
}

test('an empty tab says so, and has nothing to roll', async ({ page }) => {
  await openSurprise(page, 0)
  await expect(page.getByText('Nothing to draw here for now.')).toBeVisible()
  await expect(page.locator('.so-roll')).toBeDisabled()

  const { violations } = await new AxeBuilder({ page }).include('.so').analyze()
  expect(violations.filter(({ impact }) => impact === 'critical' || impact === 'serious')).toEqual(
    [],
  )
})

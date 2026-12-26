// The scenes of the year in review with the longest names, and the other side of a card.

import { test, expect } from '@playwright/test'
import { RIVAL } from './_fixtures/portal-year-in-review.js'
import { expectScene, faults, openYear } from './_fixtures/portal-year-stage.js'

const scene = (page, number) =>
  page
    .locator('.yb-scene')
    .nth(number - 1)
    .click()
async function reveal(page) {
  await scene(page, 7)
  await expectScene(page, 7)
  await page.getByRole('button', { name: 'Révéler' }).click()
  await expect(page.locator('.sv--met')).toBeVisible()
}

for (const [width, height] of [
  [360, 640],
  [1366, 768],
]) {
  test(`a name of fifty letters holds in the page, ${width}×${height}`, async ({ page }) => {
    // As long as the portal takes, without a space to cut it at.
    const longest = 'Alice'.repeat(10)
    await page.setViewportSize({ width, height })
    await openYear(page, {
      profile: { display_name: longest },
      rival: { ...RIVAL, display_name: longest },
    })

    await expect(page.locator('.so-hello')).toContainText(longest)
    expect(await faults(page)).toEqual([])
    await reveal(page)
    await expect.poll(() => faults(page)).toEqual([])
  })
}

test('the other side of a favourite is out of sight until it is turned', async ({ page }) => {
  await openYear(page)
  await scene(page, 5)
  const card = page.getByRole('button', { name: '1, Test Movie, 8 h 06, 4 fois' })
  const back = card.locator('.sf-back')

  await expect(back).toBeHidden()
  await card.click()
  await expect(back).toBeVisible()
  await expect(card).toHaveAttribute('aria-pressed', 'true')
  await card.click()
  await expect(back).toBeHidden()
})

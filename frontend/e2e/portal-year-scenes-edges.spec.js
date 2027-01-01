// The scenes of the year in review with the longest names, the widest frames and the longest
// time, and the other side of a card.

import { test, expect } from '@playwright/test'
import { RIVAL, YEAR } from './_fixtures/portal-year-in-review.js'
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

for (const [width, height] of [
  [360, 640],
  [375, 548],
  [375, 667],
  [768, 1024],
  [1234, 560],
  [2560, 1325],
]) {
  test(`the widest frames stay clear of all there is around, ${width}×${height}`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height })
    await openYear(page, {
      profile: { avatar_effect: 'special' },
      rival: { ...RIVAL, avatar_effect: 'special' },
    })
    await reveal(page)

    const room = await page.locator('.sv').evaluate(duel => {
      const [mine, theirs] = [...duel.querySelectorAll('.pt-avf-layer')].map(frame =>
        frame.getBoundingClientRect(),
      )
      const words = document.createRange()
      words.selectNodeContents(duel.querySelector('.sv-versus'))
      const versus = words.getBoundingClientRect()
      const box = duel.getBoundingClientRect()
      // On each side, the rays go a sixteenth past their frame.
      const rays = mine.height / 16
      return {
        left: mine.left,
        right: window.innerWidth - theirs.right,
        versus: Math.min(versus.left - mine.right, theirs.left - versus.right),
        above: mine.top - rays - box.top,
        below: box.bottom - mine.bottom - rays,
      }
    })
    for (const [side, left] of Object.entries(room)) expect(left, side).toBeGreaterThanOrEqual(0)
  })
}

test('the time of a year stays within the ring of its days', async ({ page }) => {
  await openYear(page, { review: { ...YEAR, minutes: 5780 * 60 } })
  await scene(page, 2)
  await expectScene(page, 2)
  for (const [width, height] of [
    [320, 568],
    [375, 548],
    [1234, 560],
    [1366, 768],
    [2560, 1325],
  ]) {
    await page.setViewportSize({ width, height })
    const [time, dial] = await page
      .locator('.sd-total, .sd')
      .evaluateAll(all => all.map(el => el.offsetWidth).sort((a, b) => a - b))
    // The ring is 310 wide for 550 of the dial, and the time stands above its middle.
    expect(time / dial, `${width}×${height}`).toBeLessThan(0.5)
  }
})

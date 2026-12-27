// First-login wizard, « Aides » step: the scenes of the demos are drawn at a fixed size and
// clipped, so a window that outgrows its scene loses its title or its buttons, silently.
// Fictional viewer, every API call mocked.

import { test, expect } from '@playwright/test'
import { DEFAULT_VIEWER_PROFILE } from './_fixtures/portal-auth-mocks.js'
import { openWizard } from './_fixtures/portal-wizard.js'

// What sticks out of the scene, or of its own window, in the view on screen.
const cutOff = page =>
  page.evaluate(() => {
    const inside = (inner, outer) =>
      inner.top >= outer.top &&
      inner.bottom <= outer.bottom &&
      inner.left >= outer.left - 1 &&
      inner.right <= outer.right + 1
    const scene = document.querySelector('.wzh-stage').getBoundingClientRect()
    return [...document.querySelectorAll('.wzh-frame.is-shown .wzh-pv-dialog')].flatMap(drawn => {
      const window = drawn.getBoundingClientRect()
      const parts = [...drawn.querySelectorAll('p, span')].filter(
        part => !inside(part.getBoundingClientRect(), window),
      )
      return [...(inside(window, scene) ? [] : [drawn]), ...parts].map(one =>
        one.textContent.trim(),
      )
    })
  })

for (const language of ['fr', 'en']) {
  test(`every window drawn in the demos fits its scene (${language})`, async ({ page }) => {
    await openWizard(page, { ...DEFAULT_VIEWER_PROFILE, language })
    while (!(await page.locator('.wzh-demo').isVisible())) {
      const before = await page.locator('.wz-step').getAttribute('class')
      await page.locator('.wz-next').click()
      await expect(page.locator('.wz-step')).not.toHaveClass(before)
    }
    const demos = page.locator('.wzh-demo-head .wz-chip')
    let windows = 0
    for (let demo = 0; demo < (await demos.count()); demo += 1) {
      await demos.nth(demo).click()
      const views = await page.locator('.wzh-cap').count()
      for (let view = 1; view <= views; view += 1) {
        await expect(page.locator('.wzh-stepper-count')).toContainText(`${view} `)
        windows += await page.locator('.wzh-frame.is-shown .wzh-pv-dialog').count()
        expect(await cutOff(page), `demo ${demo + 1}, view ${view}`).toEqual([])
        await page.locator('.wzh-stepper button').last().click()
      }
    }
    expect(windows).toBe(6)
  })
}

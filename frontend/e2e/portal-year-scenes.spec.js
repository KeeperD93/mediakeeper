// The year in review told in scenes: that each one holds in the page and really shows what it
// draws, from a phone to a very wide screen, and that finger, wheel and keyboard lead through it.

import AxeBuilder from '@axe-core/playwright'
import { test, expect } from '@playwright/test'
import { DEFAULT_VIEWER_PROFILE, mockAuthenticatedPortal } from './_fixtures/portal-auth-mocks.js'
import { SHORT_YEAR, YEAR, yearHandlers } from './_fixtures/portal-year-in-review.js'
import { expectScene, faults, openYear } from './_fixtures/portal-year-stage.js'

const TITLES = [
  '2026',
  'Chaque trait, un jour',
  'Un vrai oiseau de nuit',
  'Douze mois, douze titres',
  'Vos incontournables',
  'Vos records',
  'Votre plus grand rival',
  'Vos genres, à attraper',
  '9 décennies, 6\u00a0langues d’origine',
  '23 trophées',
  'Oiseau de nuit',
]

for (const [width, height] of [
  [320, 568],
  [360, 640],
  // Its browser shows its bars.
  [375, 548],
  [375, 667],
  [768, 1024],
  [1234, 560],
  [1366, 768],
  [1920, 1080],
  [2560, 1325],
  [3840, 1600],
]) {
  test(`every scene shows what it draws, ${width}×${height}`, async ({ page }) => {
    await page.setViewportSize({ width, height })
    const tracker = await openYear(page)

    for (const [i, title] of TITLES.entries()) {
      if (i) await page.keyboard.press('ArrowDown')
      await expectScene(page, i + 1)
      await expect(page.getByRole('heading', { level: 2 })).toHaveAccessibleName(new RegExp(title))
      await page.waitForLoadState('networkidle')
      if (title === 'Votre plus grand rival') {
        expect(await faults(page), `${title}, before`).toEqual([])
        await page.getByRole('button', { name: 'Révéler' }).click()
        await expect(page.getByRole('link', { name: 'Bob' })).toBeVisible()
      }
      // A scene that has just grown is scaled at the next frame.
      await expect.poll(() => faults(page), title).toEqual([])
    }
    expect(tracker.unexpected).toEqual([])
  })
}

test('the year stands whole in the middle, its last figure included', async ({ page }) => {
  for (const [width, height] of [
    [375, 667],
    [2560, 1325],
  ]) {
    await page.setViewportSize({ width, height })
    await openYear(page)
    const year = await page.locator('.so-year').evaluate(el => {
      const { left, right } = el.getBoundingClientRect()
      const style = getComputedStyle(el)
      return {
        middle: (left + right) / 2,
        // The gradient is cut at the box: tight letters end it before the last figure does.
        room: parseFloat(style.paddingRight) + parseFloat(style.letterSpacing),
      }
    })
    expect(Math.abs(year.middle - width / 2)).toBeLessThan(2)
    expect(year.room).toBeGreaterThanOrEqual(0)
    // Posters up to every corner, give or take the gap between two of them.
    const bare = await page.locator('.so-wall').evaluate(wall => {
      const near = [0, 20, 40]
      const isPoster = (x, y) =>
        document.elementsFromPoint(x, y).some(el => el.matches('.yp') && wall.contains(el))
      return [
        [0, 0],
        [1, 0],
        [0, 1],
        [1, 1],
      ].filter(([right, low]) =>
        near.every(x =>
          near.every(y => !isPoster(right ? innerWidth - 1 - x : x, low ? innerHeight - 1 - y : y)),
        ),
      )
    })
    expect(bare).toEqual([])
  }
})

test('three movies make a short and whole year', async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 667 })
  await openYear(page, { review: SHORT_YEAR })

  for (const [i, title] of [
    '2026',
    'Chaque trait',
    'Vos incontournables',
    'À votre rythme',
  ].entries()) {
    if (i) await page.getByRole('button', { name: 'Scène suivante' }).click()
    await expectScene(page, i + 1, 4)
    await expect(page.getByRole('heading', { level: 2 })).toHaveAccessibleName(new RegExp(title))
    expect(await faults(page), title).toEqual([])
  }
  await expect(page.getByRole('button', { name: 'Scène suivante' })).toHaveCount(0)
})

test('has nothing against it in any scene, for whoever cannot see it', async ({ page }) => {
  await openYear(page)
  for (let i = 1; i <= TITLES.length; i++) {
    if (i > 1) await page.keyboard.press('ArrowDown')
    await expectScene(page, i)
    const { violations } = await new AxeBuilder({ page }).include('.yst').analyze()
    expect(violations, `${TITLES[i - 1]} ${JSON.stringify(violations, null, 2)}`).toEqual([])
  }
})

test('goes by wheel, by the bar and by keyboard, and comes back to the summary', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1366, height: 768 })
  await openYear(page, { still: false })
  await page.mouse.move(700, 400)
  await page.mouse.wheel(0, 120)
  await expectScene(page, 2)

  await page.getByRole('button', { name: /^Scène 5 / }).click()
  await expectScene(page, 5)
  await page.keyboard.press('PageUp')
  await expectScene(page, 4)
  // Sideways, a fan turns; the scene stays.
  await page.getByRole('slider', { name: 'Mois de l’année' }).focus()
  await page.keyboard.press('ArrowLeft')
  await expect(page.locator('.sm-month')).toContainText('Août')
  await expectScene(page, 4)

  // Tab goes round the stage, never to the bar hidden behind.
  for (let i = 0; i < 30; i++) await page.keyboard.press('Tab')
  expect(await page.evaluate(() => !!document.activeElement.closest('.yst'))).toBe(true)

  await page.keyboard.press('Escape')
  await expect(page.locator('.yf')).toBeVisible()
  await page.getByRole('link', { name: 'Revoir en scènes' }).click()
  await expectScene(page, 1)
})

test.describe('with a finger', () => {
  test.use({ viewport: { width: 375, height: 667 }, hasTouch: true, isMobile: true })

  async function swipe(page, from, to) {
    const cdp = await page.context().newCDPSession(page)
    const send = (type, points) =>
      cdp.send('Input.dispatchTouchEvent', {
        type,
        touchPoints: points.map(([x, y]) => ({ x, y })),
      })
    await send('touchStart', [from])
    for (let i = 1; i <= 6; i++) {
      const at = from.map((start, axis) => start + ((to[axis] - start) * i) / 6)
      await send('touchMove', [at])
    }
    // The finger comes to a stop: Chromium drops the tap that follows a fling, on any page.
    await page.waitForTimeout(150)
    await send('touchMove', [to])
    await send('touchEnd', [])
  }

  test('swipes from scene to scene, and through the months sideways', async ({ page }) => {
    await openYear(page)
    await swipe(page, [180, 500], [180, 250])
    await expectScene(page, 2)
    await swipe(page, [180, 130], [180, 380])
    await expectScene(page, 1)

    await page.getByRole('button', { name: /^Scène 4 / }).tap()
    await expect(page.locator('.sm-month')).toContainText('Septembre')
    await swipe(page, [150, 320], [280, 325])
    await expect(page.locator('.sm-month')).toContainText('Août')
    await expectScene(page, 4)
    await swipe(page, [180, 420], [185, 200])
    await expectScene(page, 5)
  })

  test('has targets it can hit', async ({ page }) => {
    await openYear(page)
    for (let i = 1; i <= TITLES.length; i++) {
      if (i > 1) await page.keyboard.press('ArrowDown')
      await expectScene(page, i)
      for (const target of await page.locator('.yst button:not(.srt-decade)').all()) {
        const box = await target.boundingBox()
        // The bar shares its width between the scenes: tall, and at least a thumb's tip wide.
        const isBar = await target.evaluate(el => el.classList.contains('yb-scene'))
        expect(box.height, TITLES[i - 1]).toBeGreaterThanOrEqual(44)
        expect(box.width, TITLES[i - 1]).toBeGreaterThanOrEqual(isBar ? 24 : 44)
      }
    }
  })
})

test('the rival flies in, then stands beside the member', async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 })
  await openYear(page, { still: false, review: YEAR })
  await page.getByRole('button', { name: /^Scène 7 / }).click()
  await expectScene(page, 7)
  await page.getByRole('button', { name: 'Révéler' }).click()
  await expect(page.locator('.sv--flying')).toBeVisible()
  await expect(page.locator('.sv--met')).toBeVisible()

  const [me, them] = await page
    .locator('.sv-one')
    .evaluateAll(all => all.map(one => one.getBoundingClientRect().x))
  expect(them - me).toBeGreaterThan(150)
  await expect(page.getByRole('row')).toHaveText([
    /7.*Mois.*5/,
    /23.*Trophées.*26/,
    /21.*Niveau.*19/,
  ])
})

test('two months change places side by side, neither going through the other', async ({ page }) => {
  await openYear(page, { still: false })
  await page.getByRole('button', { name: /^Scène 4 / }).click()
  await expect(page.locator('.sm-month')).toContainText('Septembre')
  await page.waitForTimeout(1500) // the scene has risen

  const closest = page.evaluate(
    () =>
      new Promise(resolve => {
        const cards = [...document.querySelectorAll('.sm-card')].slice(7, 9) // August, September
        const middle = card => {
          const { left, width } = card.getBoundingClientRect()
          return left + width / 2
        }
        const began = performance.now()
        let least = Infinity
        const look = now => {
          const apart = Math.abs(middle(cards[0]) - middle(cards[1])) / cards[0].offsetWidth
          least = Math.min(least, apart)
          if (now - began < 1200) requestAnimationFrame(look)
          else resolve(least)
        }
        requestAnimationFrame(look)
      }),
  )
  await page.locator('.sm').press('ArrowLeft')
  await expect(page.locator('.sm-month')).toContainText('Août')
  expect(await closest).toBeGreaterThan(0.98)
})

for (const width of [320, 390, 1366]) {
  test(`the card of My profile leads to the year, whole at ${width}`, async ({ page }) => {
    await page.setViewportSize({ width, height: 800 })
    await page.emulateMedia({ reducedMotion: 'reduce' })
    await mockAuthenticatedPortal(page, {
      profile: { ...DEFAULT_VIEWER_PROFILE, language: 'fr' },
      extraOverrides: yearHandlers(),
    })
    await page.goto('/portal/me')
    const card = page.getByRole('link', { name: /^Rétrospective/ })
    await expect(card).toBeVisible()

    const seen = await card.evaluate(el => ({
      cut: [...el.querySelectorAll('.yl-title, .yl-hint')].filter(
        words => words.scrollWidth > words.clientWidth + 1,
      ).length,
      // `reduce` asks for less motion: the light, the fan and the sparks hold still.
      moving: el.getAnimations({ subtree: true }).length,
    }))
    expect(seen).toEqual({ cut: 0, moving: 0 })

    await card.click()
    await expect(page).toHaveURL(/\/portal\/wrapped/)
  })
}

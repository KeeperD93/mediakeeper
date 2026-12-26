// The year in review told in scenes: that each one holds in the page and really shows what it
// draws, from a phone to a very wide screen, and that finger, wheel and keyboard lead through it.

import AxeBuilder from '@axe-core/playwright'
import { test, expect } from '@playwright/test'
import { DEFAULT_VIEWER_PROFILE, mockAuthenticatedPortal } from './_fixtures/portal-auth-mocks.js'
import { SHORT_YEAR, YEAR, yearHandlers } from './_fixtures/portal-year-in-review.js'

const TITLES = [
  '2026',
  'Chaque trait, un jour',
  'Un vrai oiseau de nuit',
  'Douze mois, douze titres',
  'Vos incontournables',
  'Vos records',
  'Votre plus grand rival',
  'Vos genres, à attraper',
  '9 décennies, 6 langues',
  '23 trophées',
  'Oiseau de nuit',
]

async function openYear(page, { language = 'fr', still = true, ...options } = {}) {
  if (still) await page.emulateMedia({ reducedMotion: 'reduce' })
  const tracker = await mockAuthenticatedPortal(page, {
    profile: {
      ...DEFAULT_VIEWER_PROFILE,
      display_name: 'Alice',
      avatar_url: '/api/emby/user-image/1',
      tier: 'gold',
      language,
    },
    pageHandlers: yearHandlers(options),
  })
  await page.goto('/portal/wrapped')
  await expect(page.locator('.yst-scene')).toBeVisible()
  return tracker
}
const onStage = page => page.locator('.yb-scene--now')
async function expectScene(page, number, total = TITLES.length) {
  await expect(onStage(page)).toHaveAccessibleName(new RegExp(`^Scène ${number} sur ${total} `))
  await expect(page.locator('.yst-scene')).toHaveCount(1)
}

/** What a scene draws too small to be seen, blurred, out of its shape, out of the page or under a bar. */
async function faults(page) {
  return page.locator('.yst-scene').evaluate(scene => {
    const found = []
    const boxOf = el => el.getBoundingClientRect()
    const tell = (el, what) => {
      const { width, height } = boxOf(el)
      found.push(
        `${el.className || el.tagName} ${what}: ${Math.round(width)}×${Math.round(height)}`,
      )
    }
    for (const el of scene.querySelectorAll(
      '.yp, .yp img, .srt-bar, .sh-cell, .sg-bubble, .mk-avatar, .sv-unknown, .sv-share, canvas',
    )) {
      if (Math.min(boxOf(el).width, boxOf(el).height) < 8) tell(el, 'too small')
    }
    // One stretched by a tenth still looks sharp.
    for (const el of scene.querySelectorAll('img')) {
      if (boxOf(el).height > el.naturalHeight * 1.1) tell(el, 'larger than its picture')
    }
    for (const el of scene.querySelectorAll('.yp')) {
      if (Math.abs(el.offsetWidth / el.offsetHeight - 2 / 3) > 0.02) tell(el, 'out of shape')
      const image = el.querySelector('img')
      if (image && !image.naturalWidth) tell(el, 'without its image')
    }
    // A column too short for its posters lays them one over the other.
    for (const column of scene.querySelectorAll('.so-wall > div')) {
      const [first, second] = column.children
      if (second.offsetTop < first.offsetTop + first.offsetHeight) tell(second, 'over another one')
    }
    // Whatever their number, the last row of trophies stands in the middle.
    const trophies = [...scene.querySelectorAll('.st li')]
    const row = trophies.filter(one => one.offsetTop === trophies.at(-1).offsetTop)
    const middle = row.length && (boxOf(row[0]).left + boxOf(row.at(-1)).right) / 2
    if (row.length && Math.abs(middle - window.innerWidth / 2) > 2) tell(row[0], 'aside')

    const body = scene.querySelector('.yst-body')
    // The cards of the months go past the edges of a phone on purpose, and the halo of a frame can.
    for (const el of body.querySelectorAll('*')) {
      if (el.closest('.sm, .sr-only, .sk-card, .pt-avf-layer')) continue
      const { left, right, width } = boxOf(el)
      if (width && (left < -1 || right > window.innerWidth + 1)) tell(el, 'out of the page')
    }
    for (const el of body.querySelectorAll('dt, dd, li, p, td, th, button')) {
      if (el.closest('.sr-only, .srt, .sf-card') || getComputedStyle(el).display === 'inline')
        continue
      if (el.scrollWidth > el.clientWidth + 1) tell(el, `cut (${el.textContent.trim()})`)
    }
    const bar = boxOf(document.querySelector('.yb')).bottom
    const next = document.querySelector('.yst-next')
    const { top, bottom, left, right } = boxOf(body)
    if (top < bar) tell(body, 'under the bar')
    if (bottom > (next ? boxOf(next).top : window.innerHeight)) tell(body, 'under the button')
    if (Math.abs((left + right) / 2 - window.innerWidth / 2) > 2) tell(body, 'aside')
    return found
  })
}

for (const [width, height] of [
  [360, 640],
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

// The smileys of the news of « What's new today? »: the thumb in the corner of the card, which
// grows no taller for it, the others behind an arrow; reachable by a thumb and by the keyboard in
// both views, kept only once the server kept them, and gone when they are cut meanwhile. Two
// clicks in the same place never leave a smiley nobody chose.
// Fictional news, every API call mocked.

import { test, expect } from '@playwright/test'
import AxeBuilder from '@axe-core/playwright'
import { jsonResponse } from './_fixtures/api-mocks.js'
import { DEFAULT_VIEWER_PROFILE } from './_fixtures/portal-auth-mocks.js'
import { DIGEST, openDigest } from './_fixtures/portal-daily-digest.js'

const NEWS = [
  { ...DIGEST.news[0], reactions: { counts: { like: 12, party: 3 }, mine: 'party' } },
  { ...DIGEST.news[1], reactions: { counts: {}, mine: null } },
  { ...DIGEST.news[2], reactions: null },
]
const corner = scope => scope.getByRole('group', { name: 'Réagir à cette actualité' })
const smileys = scope => scope.getByRole('button', { name: / : .*réactions?$/ })
const arrow = scope => scope.getByRole('button', { name: /^(Plus|Moins) de réactions$/ })
const thumbOf = scope => scope.getByRole('button', { name: "J'aime" })
const boxesOf = buttons =>
  buttons.evaluateAll(all => all.map(one => one.getBoundingClientRect().toJSON()))

/** What the arrow draws, without the empty space of its icon, and what stands on either side. */
const aroundArrow = scope =>
  arrow(scope).evaluate(button => {
    const icon = button.querySelector('svg')
    const { left, width, top } = icon.getBoundingClientRect()
    const scale = width / icon.viewBox.baseVal.width
    const drawn = icon.querySelector('path').getBBox()
    const stroke = parseFloat(getComputedStyle(icon).strokeWidth) / 2
    const to = left + (drawn.x + drawn.width + stroke) * scale
    const foot = button.closest('.nre-foot')
    const smileys = [...foot.querySelectorAll('.nsm-pill')]
    const pills = smileys.map(one => one.getBoundingClientRect())
    const inLine = pills.filter(one => one.top < top && one.bottom > top)
    const keepsItsClicks = (pill, at) => {
      const { left, right, top, height } = at
      const y = top + height / 2
      return [left + 1, right - 1].every(x => pill.contains(document.elementFromPoint(x, y)))
    }
    const zone = button.getBoundingClientRect()
    const others = [...foot.querySelectorAll('button')].filter(one => one !== button)
    return {
      toTheRight: Math.min(...inLine.map(one => one.left - to).filter(gap => gap > -1)),
      zone: [Math.round(zone.width), Math.round(zone.height)],
      takesClicksOf: smileys.filter((one, index) => !keepsItsClicks(one, pills[index])).length,
      covers: others
        .map(one => one.getBoundingClientRect())
        .filter(
          one =>
            one.right > zone.left + 0.5 &&
            one.left < zone.right - 0.5 &&
            one.bottom > zone.top + 0.5 &&
            one.top < zone.bottom - 0.5,
        ).length,
    }
  })

/** Two clicks in the same place count for one when they are this close. */
const pastADoubleClick = page => page.waitForTimeout(600)

/** Answers the next reactions, and returns what was sent. */
async function serve(page, answer) {
  const sent = []
  await page.route(/\/api\/portal\/news\/\d+\/reaction$/, (route, request) => {
    sent.push([new URL(request.url()).pathname, request.postDataJSON()])
    return answer(route)
  })
  return sent
}

test.beforeEach(({ page: _page }, testInfo) => {
  test.skip(testInfo.project.name !== 'chromium-desktop', 'sizes are set by the test')
})

for (const compact of [false, true]) {
  const view = compact ? 'compact' : 'full'
  const [card, row, body] = compact
    ? ['.ddc-news', '.ddc-row-item', '.ddc-rowbody']
    : ['.dd-news', '.dd-more-row', '.dd-more-body']

  for (const [width, height] of [
    [320, 568],
    [360, 780],
    [390, 844],
    [1366, 768],
    [2560, 1325],
  ]) {
    test(`the thumb in the corner, the others one tap away at ${width} by ${height}, ${view} view`, async ({
      page,
    }) => {
      await page.setViewportSize({ width, height })
      const tracker = await openDigest(page, compact, { news: NEWS })
      await page.locator(row).first().click()
      // The choice of the reader shows, folded or not; on the second item there is none yet.
      for (const [place, folded] of [
        [card, 2],
        [body, 1],
      ]) {
        const scope = page.locator(place)
        await expect(smileys(scope)).toHaveCount(folded)
        // In the middle of the window: what opens below is in sight, nothing has to scroll.
        await scope.evaluate(one => one.scrollIntoView({ block: 'center' }))
        const edge = await scope.boundingBox()
        const before = await thumbOf(scope).boundingBox()
        expect(edge.x + edge.width - before.x - before.width).toBeLessThanOrEqual(24)
        expect(edge.y + edge.height - before.y - before.height).toBeLessThanOrEqual(12)

        await arrow(scope).click()
        await expect(smileys(scope)).toHaveCount(6)
        expect(await thumbOf(scope).boundingBox()).toEqual(before)
        for (const box of await boxesOf(smileys(scope))) {
          expect(Math.min(box.width, box.height)).toBeGreaterThanOrEqual(44)
          expect(box.left).toBeGreaterThanOrEqual(edge.x)
          expect(box.right).toBeLessThanOrEqual(edge.x + edge.width)
        }
        // Two lines at most, and a single one where it is long enough.
        const lines = new Set((await boxesOf(smileys(scope))).map(box => Math.round(box.y)))
        expect(lines.size).toBeLessThanOrEqual(width < 768 ? 2 : 1)

        await pastADoubleClick(page)
        await arrow(scope).click()
        await expect(smileys(scope)).toHaveCount(folded)
      }
      expect(tracker.unexpected).toEqual([])
    })
  }

  for (const width of [360, 390, 1366, 2560]) {
    test(`the arrow stays against the bubble beside it at ${width}, ${view} view`, async ({
      page,
    }) => {
      await page.setViewportSize({ width, height: 1000 })
      await openDigest(page, compact, { news: NEWS })
      await page.locator(row).first().click()
      // Beside the other smiley the reader chose, then beside the thumb.
      for (const place of [card, body]) {
        const scope = page.locator(place)
        await arrow(scope).click()
        const [first, second] = await boxesOf(scope.locator('.nre-more .nsm-pill'))
        const between = first.left - second.right + 0.5
        const open = await aroundArrow(scope)
        expect(open.toTheRight).toBeLessThanOrEqual(between)
        expect(open).toMatchObject({ covers: 0, takesClicksOf: 0 })
        // Folded or not, the same place: a second click there never falls on a smiley.
        const zone = [width < 768 ? 44 : 24, 44]
        expect(open.zone).toEqual(zone)
        const unfolded = await arrow(scope).boundingBox()

        await pastADoubleClick(page)
        await arrow(scope).click()
        const folded = await aroundArrow(scope)
        expect(folded.toTheRight).toBeLessThanOrEqual(between)
        expect(folded).toMatchObject({ covers: 0, takesClicksOf: 0, zone })
        expect(await arrow(scope).boundingBox()).toEqual(unfolded)
      }
    })
  }

  for (const width of [390, 1366, 2560]) {
    test(`two clicks in the same place leave no smiley nobody chose at ${width}, ${view} view`, async ({
      page,
    }) => {
      await page.setViewportSize({ width, height: 1000 })
      await openDigest(page, compact, { news: NEWS })
      await page.locator(row).first().click()
      const sent = await serve(page, route => {
        const { reaction } = route.request().postDataJSON()
        return jsonResponse({ reactions: { counts: {}, mine: reaction } })(route)
      })
      const scope = page.locator(body)
      await scope.evaluate(one => one.scrollIntoView({ block: 'center' }))
      const { x, y, width: wide, height } = await arrow(scope).boundingBox()
      for (const across of [1, wide / 2, wide - 1]) {
        const wasOpen = await arrow(scope).getAttribute('aria-expanded')
        await page.mouse.dblclick(x + across, y + height / 2)
        // Counted for one, it opens or folds, and stays so.
        await expect(arrow(scope)).not.toHaveAttribute('aria-expanded', wasOpen)
        await pastADoubleClick(page)
      }
      expect(sent).toEqual([])

      // On a smiley, the second click takes nothing back.
      await thumbOf(scope).dblclick({ delay: 120 })
      await expect(thumbOf(scope)).toHaveAttribute('aria-pressed', 'true')
      expect(sent.map(([, { reaction }]) => reaction)).toEqual(['like'])
    })
  }

  for (const [width, height] of [
    [360, 640],
    [390, 844],
  ]) {
    test(`two taps on the arrow at the bottom of a phone of ${width} leave no smiley, ${view} view`, async ({
      page,
    }) => {
      await page.setViewportSize({ width, height })
      await openDigest(page, compact, { news: NEWS })
      await page.locator(row).first().click()
      const sent = await serve(page, jsonResponse({ reactions: { counts: {}, mine: 'laugh' } }))
      const scope = page.locator(body)
      for (const wait of [180, 350]) {
        // Come to by scrolling down: the line that opens below makes the window scroll.
        await arrow(scope).evaluate(one => one.scrollIntoView({ block: 'end' }))
        const { x, y, width: wide, height: tall } = await arrow(scope).boundingBox()
        await page.mouse.click(x + wide / 2, y + tall / 2)
        await page.waitForTimeout(wait)
        await page.mouse.click(x + wide / 2, y + tall / 2)
        await expect(arrow(scope)).toHaveAttribute('aria-expanded', 'true')
        await pastADoubleClick(page)
        await arrow(scope).click()
        await pastADoubleClick(page)
      }
      expect(sent).toEqual([])
    })
  }

  test(`a news item counts as seen once its title was on screen, ${view} view`, async ({
    page,
  }) => {
    await page.setViewportSize({ width: 360, height: compact ? 300 : 640 })
    const seen = []
    page.on('request', request => {
      if (request.url().endsWith('/api/portal/news/seen')) seen.push(...request.postDataJSON().news)
    })
    const many = Array.from({ length: 8 }, (_, i) => ({
      ...DIGEST.news[0],
      id: i + 1,
      title: `Test news ${i + 1}`,
      is_new: true,
    }))
    await openDigest(page, compact, { news: many })
    await expect.poll(() => seen).toContain(1)
    expect(seen.length).toBeLessThan(8)
    await page.locator(row).last().scrollIntoViewIfNeeded()
    await expect.poll(() => seen).toContain(8)
    // Each once, however often it comes back on screen.
    await page.locator(card).scrollIntoViewIfNeeded()
    expect(new Set(seen).size).toBe(seen.length)
  })

  for (const width of [360, 390, 1366]) {
    test(`the smileys add nothing to the height of the card at ${width}, ${view} view`, async ({
      page,
    }) => {
      await page.setViewportSize({ width, height: 844 })
      await openDigest(page, compact, { news: NEWS })
      const scope = page.locator(card)
      const placeOf = async one => {
        const { x, y, height } = await one.boundingBox()
        return { left: Math.round(x), top: Math.round(y), height: Math.round(height) }
      }
      const { height } = await placeOf(scope)
      const { left, ...line } = await placeOf(scope.getByRole('button', { name: 'Lire la suite' }))
      expect(await placeOf(thumbOf(scope))).toMatchObject(line)
      // In line with the title, past the picture, unless a narrow phone needs that room.
      const title = await placeOf(scope.getByRole('heading', { name: 'Test news 1' }))
      if (width >= 390) expect(left).toBe(title.left)
      await serve(page, jsonResponse({ detail: 'news_reactions_off' }, 409))
      await thumbOf(scope).click()
      await expect(corner(scope)).toBeHidden()
      expect((await placeOf(scope)).height).toBe(height)
    })
  }

  test(`the keyboard alone leaves a smiley, changes it and takes it back, ${view} view`, async ({
    page,
  }) => {
    await openDigest(page, compact, { news: NEWS })
    const counts = { like: 12, party: 2 }
    const sent = await serve(page, route => {
      const { reaction } = route.request().postDataJSON()
      const now = reaction ? { ...counts, [reaction]: (counts[reaction] ?? 0) + 1 } : counts
      return jsonResponse({ reactions: { counts: now, mine: reaction } })(route)
    })
    const scope = page.locator(card)
    const chosen = scope.getByRole('button', { pressed: true })
    await expect(chosen).toHaveAccessibleName('Bravo : 3 réactions')

    await scope.getByRole('button', { name: 'Lire la suite' }).focus()
    for (const name of ["J'aime : 12 réactions", 'Bravo : 3 réactions', 'Plus de réactions']) {
      await page.keyboard.press('Tab')
      await expect(scope.getByRole('button', { name })).toBeFocused()
    }
    await page.keyboard.press('Enter')
    await expect(scope.getByRole('button', { name: 'Moins de réactions' })).toBeFocused()
    await expect(arrow(scope)).toHaveAttribute('aria-expanded', 'true')
    await page.keyboard.press('Tab')
    await expect(scope.getByRole('button', { name: "J'adore : aucune réaction" })).toBeFocused()
    await page.keyboard.press('Enter')

    // Kept, it folds: the keyboard is still on the same smiley, now beside the thumb.
    await expect(arrow(scope)).toHaveAttribute('aria-expanded', 'false')
    await expect(chosen).toHaveCount(1)
    await expect(chosen).toHaveAccessibleName("J'adore : 1 réaction")
    await expect(chosen).toBeFocused()
    await expect(scope.getByRole('status')).toHaveText("Votre réaction est enregistrée : J'adore.")

    await page.keyboard.press('Space')
    await expect(chosen).toHaveCount(0)
    await expect(arrow(scope)).toBeFocused()
    await expect(scope.getByRole('status')).toHaveText('Votre réaction est retirée.')
    await page.keyboard.press('Enter')
    const member = DEFAULT_VIEWER_PROFILE.user_id
    expect(sent).toEqual([
      ['/api/portal/news/1/reaction', { member, reaction: 'love' }],
      ['/api/portal/news/1/reaction', { member, reaction: null }],
    ])
    const results = await new AxeBuilder({ page }).include('.dd-panel').analyze()
    expect(results.violations, JSON.stringify(results.violations, null, 2)).toEqual([])
  })

  test(`a refusal changes nothing on screen, or hides what was cut, ${view} view`, async ({
    page,
  }) => {
    await openDigest(page, compact, { news: NEWS })
    const bar = corner(page.locator(card))
    await serve(page, jsonResponse({ detail: 'boom' }, 500))
    await bar.getByRole('button', { name: "J'aime" }).click()
    await expect(page.getByText("Votre réaction n'est pas partie. Réessayez.")).toBeVisible()
    await expect(bar.getByRole('button', { pressed: true })).toHaveAccessibleName(
      'Bravo : 3 réactions',
    )

    await serve(page, jsonResponse({ detail: 'news_reactions_off' }, 409))
    await bar.getByRole('button', { name: "J'aime" }).press('Enter')
    await expect(
      page.getByText("Les réactions viennent d'être coupées sur cette actualité."),
    ).toBeVisible()
    await expect(bar).toBeHidden()
    await expect(page.getByRole('dialog', { name: "Quoi de neuf aujourd'hui ?" })).toBeVisible()
  })
}

test('a smiley chosen while another one is on its way leaves next', async ({ page }) => {
  await openDigest(page, false, { news: NEWS })
  const waiting = []
  const sent = await serve(page, route => new Promise(done => waiting.push([route, done])))
  const answer = async mine => {
    await expect.poll(() => waiting.length).toBe(1)
    const [route, done] = waiting.pop()
    await jsonResponse({ reactions: { counts: { [mine]: 1 }, mine } })(route)
    done()
  }
  const scope = page.locator('.dd-news')
  await thumbOf(scope).click()
  await arrow(scope).click()
  await scope.getByRole('button', { name: "J'adore" }).click()
  await answer('like')
  await answer('love')
  await expect(scope.getByRole('button', { pressed: true })).toHaveAccessibleName(
    "J'adore : 1 réaction",
  )
  expect(sent.map(([, { reaction }]) => reaction)).toEqual(['like', 'love'])
})

test.describe('on a wide touch screen', () => {
  test.use({ hasTouch: true, isMobile: true, viewport: { width: 1180, height: 820 } })

  test('the others open below, and a finger still has all it needs on the arrow', async ({
    page,
  }) => {
    await openDigest(page, false, { news: NEWS })
    const scope = page.locator('.dd-news')
    await arrow(scope).tap()
    await expect(smileys(scope)).toHaveCount(6)
    expect(await aroundArrow(scope)).toMatchObject({ zone: [44, 44], covers: 0 })
  })
})

test('the line that opens under the edge of a phone comes in sight', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await openDigest(page, false, { news: NEWS })
  const scope = page.locator('.dd-news')
  const { y, height } = await thumbOf(scope).boundingBox()
  const edge = Math.ceil(y + height)
  await page.setViewportSize({ width: 390, height: edge })
  await arrow(scope).click()
  await expect(smileys(scope)).toHaveCount(6)
  for (const { bottom } of await boxesOf(smileys(scope)))
    expect(Math.floor(bottom)).toBeLessThanOrEqual(edge)
})

test('the smileys slide in, unless less motion is asked for', async ({ page }) => {
  await openDigest(page, false, { news: NEWS })
  const motion = () =>
    page.locator('.dd-news .nre-more').evaluate(one =>
      [one, one.previousElementSibling.querySelector('svg')].map(el => {
        const { animationName, transitionProperty } = getComputedStyle(el)
        return [animationName, transitionProperty]
      }),
    )
  await arrow(page.locator('.dd-news')).click()
  expect(await motion()).toEqual([
    ['none', 'all'],
    ['none', 'none'],
  ])
  await page.emulateMedia({ reducedMotion: 'no-preference' })
  expect(await motion()).toEqual([
    [expect.stringMatching('nre-unfold'), 'all'],
    ['none', 'transform'],
  ])
})

test('the window says which titles were shown, and what was opened', async ({ page }) => {
  const noted = []
  page.on('request', request => {
    const found = /\/news\/(seen|\d+\/opened)$/.exec(new URL(request.url()).pathname)
    if (found) noted.push([found[1], ...(request.postDataJSON()?.news ?? [])])
  })
  await openDigest(page, false, { news: NEWS })
  await page.route('**/api/portal/daily-digest/view', jsonResponse({ compact: true }))
  await page.getByRole('switch', { name: 'Vue compacte' }).click()
  await expect(page.locator('.ddc-news')).toBeVisible()
  expect(noted).toEqual([['seen', 1, 2, 3]])
  await page.getByRole('button', { name: 'Lire la suite' }).click()
  await page.locator('.ddc-row-item').first().click()
  await expect.poll(() => noted).toEqual([['seen', 1, 2, 3], ['1/opened'], ['2/opened']])
})

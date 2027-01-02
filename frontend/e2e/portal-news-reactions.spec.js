// The smileys under the news of « What's new today? »: reachable by a thumb and by the keyboard
// in both views, kept only once the server kept them, and gone when they are cut meanwhile.
// Fictional news, every API call mocked.

import { test, expect } from '@playwright/test'
import AxeBuilder from '@axe-core/playwright'
import { jsonResponse } from './_fixtures/api-mocks.js'
import { DIGEST, openDigest } from './_fixtures/portal-daily-digest.js'

const NEWS = [
  { ...DIGEST.news[0], reactions: { counts: { like: 12, party: 3 }, mine: 'party' } },
  { ...DIGEST.news[1], reactions: { counts: {}, mine: null } },
  { ...DIGEST.news[2], reactions: null },
]
const smileys = scope => scope.getByRole('group', { name: 'Réagir à cette actualité' })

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

  for (const [width, height, lines] of [
    [320, 568, 2],
    [390, 844, 1],
    [1366, 768, 1],
    [2560, 1325, 1],
  ]) {
    test(`a thumb reaches each of the six at ${width} by ${height}, ${view} view`, async ({
      page,
    }) => {
      await page.setViewportSize({ width, height })
      const tracker = await openDigest(page, compact, { news: NEWS })
      await page.locator(row).first().click()
      for (const place of [card, body]) {
        const buttons = smileys(page.locator(place)).getByRole('button')
        await expect(buttons).toHaveCount(6)
        const boxes = await buttons.evaluateAll(all =>
          all.map(one => {
            const { x, y, width, height } = one.getBoundingClientRect()
            return { x, y, width, height }
          }),
        )
        for (const box of boxes) {
          expect(Math.min(box.width, box.height)).toBeGreaterThanOrEqual(44)
          expect(box.x + box.width).toBeLessThanOrEqual(width)
        }
        expect(new Set(boxes.map(box => box.y)).size).toBeLessThanOrEqual(lines)
      }
      expect(tracker.unexpected).toEqual([])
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
    const bar = smileys(page.locator(card))
    await expect(bar.getByRole('button', { pressed: true })).toHaveAccessibleName(
      'Bravo : 3 réactions',
    )

    await bar.getByRole('button', { name: "J'adore" }).focus()
    await page.keyboard.press('Enter')
    const love = bar.getByRole('button', { name: "J'adore : 1 réaction" })
    await expect(love).toHaveAttribute('aria-pressed', 'true')
    await expect(love).toBeFocused()
    await expect(bar.getByRole('status')).toHaveText("Votre réaction est enregistrée : J'adore.")
    await expect(bar.getByRole('button', { pressed: true })).toHaveCount(1)

    await page.keyboard.press('Space')
    await expect(bar.getByRole('button', { pressed: true })).toHaveCount(0)
    await expect(bar.getByRole('status')).toHaveText('Votre réaction est retirée.')
    expect(sent).toEqual([
      ['/api/portal/news/1/reaction', { reaction: 'love' }],
      ['/api/portal/news/1/reaction', { reaction: null }],
    ])
    const results = await new AxeBuilder({ page }).include('.dd-panel').analyze()
    expect(results.violations, JSON.stringify(results.violations, null, 2)).toEqual([])
  })

  test(`a refusal changes nothing on screen, or hides what was cut, ${view} view`, async ({
    page,
  }) => {
    await openDigest(page, compact, { news: NEWS })
    const bar = smileys(page.locator(card))
    await serve(page, jsonResponse({ detail: 'boom' }, 500))
    await bar.getByRole('button', { name: "J'aime" }).click()
    await expect(page.getByText("Votre réaction n'est pas partie. Réessayez.")).toBeVisible()
    await expect(bar.getByRole('button', { pressed: true })).toHaveAccessibleName(
      'Bravo : 3 réactions',
    )

    await serve(page, jsonResponse({ detail: 'news_reactions_off' }, 409))
    await bar.getByRole('button', { name: "J'aime" }).click()
    await expect(
      page.getByText("Les réactions viennent d'être coupées sur cette actualité."),
    ).toBeVisible()
    await expect(bar).toBeHidden()
    await expect(page.getByRole('dialog', { name: "Quoi de neuf aujourd'hui ?" })).toBeVisible()
  })
}

test('the window says what was seen and opened, and nothing of what was not', async ({ page }) => {
  const noted = []
  page.on('request', request => {
    const found = /\/news\/(\d+\/(?:seen|opened))$/.exec(new URL(request.url()).pathname)
    if (found) noted.push(found[1])
  })
  await openDigest(page, false, { news: NEWS })
  await page.route('**/api/portal/daily-digest/view', jsonResponse({ compact: true }))
  await page.getByRole('switch', { name: 'Vue compacte' }).click()
  await expect(page.locator('.ddc-news')).toBeVisible()
  expect(noted).toEqual(['1/seen'])
  await page.getByRole('button', { name: 'Lire la suite' }).click()
  await page.locator('.ddc-row-item').first().click()
  await expect.poll(() => noted).toEqual(['1/seen', '1/opened', '2/opened'])
})

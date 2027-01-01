// A formatted news item in « What's new today? »: both views, closed and open, on a phone, a
// laptop and a wide screen. Whatever it says, it stays in its card. Fictional news.

import { test, expect } from '@playwright/test'
import AxeBuilder from '@axe-core/playwright'
import { DIGEST, openDigest } from './_fixtures/portal-daily-digest.js'

const giant = '<span style="font-size: 2em;">'
const FORMATTED =
  '<h2>Hello everyone</h2><p>One <strong>bold</strong> word, a ' +
  '<mark style="background-color: #fde68a;">highlight</mark>, a <a href="/portal">link</a>, and ' +
  `enough words to fill more than two lines on any screen. ${'Some more words. '.repeat(30)}</p>` +
  '<ul><li><p>First</p></li><li><p>Second</p></li></ul><ol><li><p>Step</p></li></ol>' +
  `<p>${'x'.repeat(300)}</p><p>${giant.repeat(6)}Giant${'</span>'.repeat(6)}</p>` +
  '<blockquote><p>The end</p></blockquote>'

const item = (id, changes) => ({ ...DIGEST.news[1], id, title: `News ${id}`, ...changes })
const NEWS = [
  item(1, { content: FORMATTED, type: 'announcement', pinned: true }),
  item(2, { content: FORMATTED }),
]

/** How far anything of the text goes past the card that holds it, and the card past the window. */
const spills = (page, card) =>
  page.locator(card).evaluateAll(cards =>
    cards.map(one => {
      const edge = one.getBoundingClientRect()
      const panel = one.closest('.dd-panel').getBoundingClientRect()
      return Math.max(
        edge.right - panel.right,
        panel.left - edge.left,
        one.scrollWidth - one.clientWidth,
      )
    }),
  )

test.beforeEach(({ page: _page }, testInfo) => {
  test.skip(testInfo.project.name !== 'chromium-desktop', 'sizes are set by the test')
})

for (const [width, height] of [
  [375, 667],
  [1366, 768],
  [2560, 1325],
]) {
  test(`stays in its card at ${width} by ${height}, in the full view`, async ({ page }) => {
    await page.setViewportSize({ width, height })
    await openDigest(page, false, { news: NEWS })
    const card = page.locator('.dd-news')
    await expect(card.getByRole('heading', { name: 'Hello everyone' })).toBeVisible()
    await expect(card.getByText('First')).toBeHidden()

    await card.getByRole('button', { name: 'Lire la suite' }).click()
    await expect(card.getByText('The end')).toBeVisible()
    await page.getByRole('button', { name: /News 2/ }).click()
    await expect(page.locator('.dd-more-body').getByText('The end')).toBeVisible()
    for (const spill of await spills(page, '.dd-news, .dd-more-item')) {
      expect(spill).toBeLessThanOrEqual(0)
    }
  })

  test(`stops at two lines at ${width} by ${height}, in the compact view`, async ({ page }) => {
    await page.setViewportSize({ width, height })
    await openDigest(page, true, { news: NEWS })
    const card = page.locator('.ddc-news')
    const text = card.locator('.ddc-text')
    await expect(card.getByText('First')).toBeHidden()
    expect((await text.boundingBox()).height).toBeLessThan(60)

    await card.getByRole('button', { name: 'Lire la suite' }).click()
    await expect(card.getByText('The end')).toBeVisible()
    await page.getByRole('button', { name: /News 2/ }).click()
    await expect(page.locator('.ddc-rowbody').getByText('The end')).toBeVisible()
    for (const spill of await spills(page, '.ddc-news, .ddc-morelist')) {
      expect(spill).toBeLessThanOrEqual(0)
    }
  })
}

const WORDS = 'Enough words to fill more than two lines on any screen. '.repeat(12)
for (const [name, content] of Object.entries({
  paragraph: `<p>${WORDS}</p>`,
  quote: `<blockquote><p>${WORDS}</p></blockquote>`,
  code: `<pre><code>${WORDS}</code></pre>`,
  list: `<ul><li><p>${WORDS}</p></li><li><p>${WORDS}</p></li></ul>`,
})) {
  test(`shows no part of a third line: ${name}`, async ({ page }) => {
    await openDigest(page, true, { news: [item(1, { content })] })
    // The lines whose top can be seen, and how far each goes past the cut.
    const past = await page.locator('.ddc-text').evaluate(box => {
      const words = document.createRange()
      words.selectNodeContents(box.querySelector('p, code'))
      const cut = box.getBoundingClientRect().bottom
      const lines = [...words.getClientRects()].filter(line => line.top < cut - 1)
      // A line holds several boxes: its words, the three dots, the frame of some code.
      return [...new Set(lines.map(line => Math.round(line.bottom - cut)))]
    })
    expect(past).toHaveLength(2)
    for (const line of past) expect(line).toBeLessThanOrEqual(0)
  })
}

test('keeps the space under a quote that is not cut', async ({ page }) => {
  await openDigest(page, true, {
    news: [item(1, { content: '<blockquote><p>x</p></blockquote>' })],
  })
  const quote = page.locator('.ddc-text blockquote')
  await expect(quote).toHaveCSS(
    'padding-bottom',
    await quote.evaluate(one => getComputedStyle(one).paddingTop),
  )
})

for (const compact of [false, true]) {
  test(`cuts no number of a list, ${compact ? 'compact' : 'full'} view`, async ({ page }) => {
    const line = '<li><p>Line</p></li>'
    const content = `<p>${WORDS}</p><ol>${line.repeat(120)}</ol><ol start="2027">${line}</ol>`
    await openDigest(page, compact, { news: [item(1, { content })] })
    await page.getByRole('button', { name: 'Lire la suite' }).click()
    const room = await page.locator('.news-text ol').evaluateAll(lists =>
      lists.map(list => {
        const style = getComputedStyle(list)
        const ruler = document.createElement('canvas').getContext('2d')
        ruler.font = `${style.fontWeight} ${style.fontSize} ${style.fontFamily}`
        const last = list.start + list.children.length - 1
        return parseFloat(style.paddingLeft) - ruler.measureText(`${last}.`).width
      }),
    )
    expect(room).toHaveLength(2)
    for (const left of room) expect(left).toBeGreaterThan(0)
  })
}

test('a link past the two lines opens the text when the keyboard reaches it', async ({ page }) => {
  const content = `<p>The start, <a href="/portal">near</a>. ${WORDS}<a href="/portal">Far</a></p>`
  await openDigest(page, true, { news: [item(1, { content })] })
  const text = page.locator('.ddc-text')
  const more = page.getByRole('button', { name: /Lire la suite|Réduire/ })

  await text.getByRole('link', { name: 'near' }).focus()
  await expect(more).toHaveAttribute('aria-expanded', 'false')
  await page.keyboard.press('Tab')

  const far = text.getByRole('link', { name: 'Far' })
  await expect(far).toBeFocused()
  await expect(more).toHaveAttribute('aria-expanded', 'true')
  await expect(far).toBeInViewport()
  expect(await text.evaluate(one => one.scrollTop)).toBe(0)
})

for (const compact of [false, true]) {
  test(`keeps the lines of an XP boost apart, ${compact ? 'compact' : 'full'} view`, async ({
    page,
  }) => {
    const boost = {
      id: 1,
      name: 'Double XP',
      description: 'For everyone:\n- movies\n- series\n\nEnjoy!',
      multiplier: 2,
      ends_at: new Date(Date.now() + 86400e3).toISOString(),
      ends_local: '2027-01-02T10:00:00',
      actions: [],
      libraries: [],
    }
    await openDigest(page, compact, { news: NEWS, xp_boosts: [boost] })
    await page.locator('.dd-boost-row > button, .dd-more-item--boost > button').click()
    const text = page.getByText('For everyone:')
    expect(await text.evaluate(one => one.innerText)).toBe('For everyone:\n- movies\n- series')
  })

  test(`reads well for everyone, ${compact ? 'compact' : 'full'} view`, async ({ page }) => {
    await openDigest(page, compact, { news: NEWS })
    await page.getByRole('button', { name: 'Lire la suite' }).click()
    await expect(page.getByText('The end')).toBeVisible()
    await expect(page.locator('.news-text ul').first()).toHaveCSS('list-style-type', 'disc')
    await expect(page.locator('.news-text ol').first()).toHaveCSS('list-style-type', 'decimal')
    const results = await new AxeBuilder({ page }).include('.dd-panel').analyze()
    expect(results.violations, JSON.stringify(results.violations, null, 2)).toEqual([])
  })
}

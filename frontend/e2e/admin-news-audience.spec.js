// The numbers of the news in the administration, and the names behind them: readable on a phone,
// a laptop and a wide screen, and by the keyboard alone. Fictional members, every API call mocked.

import { test, expect } from '@playwright/test'
import AxeBuilder from '@axe-core/playwright'
import { jsonResponse, mockApi } from './_fixtures/api-mocks.js'
import { ADMIN_SIGN_IN_ANSWER } from './_fixtures/portal-auth-mocks.js'

const LONG_TITLE = 'A very long title that goes on and on, far past the width of any phone there is'
const item = (id, changes) => ({
  id,
  title: `News ${id}`,
  content: '<p>First.</p><p>Second.</p>',
  type: 'announcement',
  image_url: null,
  pinned: false,
  reactions_enabled: true,
  counted_from_start: true,
  start_at: null,
  end_at: null,
  created_at: '2026-12-01T10:00:00Z',
  updated_at: '2026-12-01T10:00:00Z',
  stats: { seen: 52, opened: 30, opens: 41, reactions: { like: 12, love: 3, party: 1 } },
  ...changes,
})
const ITEMS = [
  // Out before the numbers, its reactions cut since: all a row can say.
  item(3, {
    title: LONG_TITLE,
    pinned: true,
    type: 'maintenance',
    counted_from_start: false,
    reactions_enabled: false,
  }),
  item(2, { stats: { seen: 0, opened: 0, opens: 0, reactions: {} } }),
]
const member = n => ({
  name: n === 2 ? 'Averylongnamewithoutanyspaceinsideitself' : `Member ${n}`,
  username: `member${n}`,
  seen_at: '2026-12-01T12:00:00Z',
  opens: n % 3,
  first_opened_at: n % 3 ? '2026-12-01T12:00:00Z' : null,
  last_opened_at: n % 3 ? '2026-12-04T12:00:00Z' : null,
  reaction: n % 2 ? 'love' : null,
  reacted_at: n % 2 ? '2026-12-02T12:00:00Z' : null,
})

async function openNews(page) {
  await page.addInitScript(() => window.localStorage.setItem('mediakeeper_locale', 'fr'))
  await page.emulateMedia({ reducedMotion: 'reduce' })
  const asked = []
  const signedIn = pathname => ({
    name: pathname,
    match: url => url.pathname === pathname,
    handler: jsonResponse(ADMIN_SIGN_IN_ANSWER),
  })
  await mockApi(page, {
    overrides: [
      signedIn('/api/auth/me'),
      signedIn('/api/portal/auth/me'),
      {
        name: 'news-audience',
        match: url => url.pathname === '/api/portal/news/3/audience',
        handler: (route, request) => {
          const { searchParams } = new URL(request.url())
          asked.push(searchParams.toString())
          const first = searchParams.get('page') === '1' ? 1 : 51
          const items = Array.from({ length: first === 1 ? 50 : 2 }, (_, n) => member(first + n))
          return jsonResponse({ total: 52, items, stats: ITEMS[0].stats })(route)
        },
      },
      {
        name: 'news-list',
        match: url => url.pathname === '/api/portal/news/admin',
        handler: (route, request) => {
          const isPast = new URL(request.url()).searchParams.get('past') === 'true'
          const items = isPast ? [item(1, { end_at: '2026-12-09T10:00:00Z' })] : ITEMS
          return jsonResponse({ items, next_cursor: null, has_more: false })(route)
        },
      },
      {
        name: 'backoffice-shell',
        match: url => !url.pathname.startsWith('/api/portal/news'),
        handler: jsonResponse({ items: [] }),
      },
    ],
  })
  await page.goto('/admin/portal?tab=news')
  await expect(page.getByText(LONG_TITLE)).toBeVisible()
  return asked
}

test.beforeEach(({ page: _page }, testInfo) => {
  test.skip(testInfo.project.name !== 'chromium-desktop', 'sizes are set by the test')
})

for (const [width, height] of [
  [390, 844],
  [1366, 768],
  [2560, 1325],
]) {
  test(`the names unfold inside the page at ${width} by ${height}`, async ({ page }) => {
    await page.setViewportSize({ width, height })
    await openNews(page)
    const past = page.getByRole('region', { name: 'Historique' })
    await expect(past.getByText('News 1')).toBeVisible()
    await expect(past.getByText('Expirée')).toBeVisible()
    await page.getByRole('button', { name: 'Voir qui' }).first().click()
    await expect(page.getByText('Member 1', { exact: true })).toBeVisible()
    await expect(page.getByText('Parue avant la mise à jour', { exact: false })).toBeVisible()

    const row = page.locator('.pt-news-row').first()
    const spill = await row.evaluate(one => {
      const edge = one.getBoundingClientRect().right
      return Math.max(
        ...[...one.querySelectorAll('*')].map(el => el.getBoundingClientRect().right - edge),
      )
    })
    expect(spill).toBeLessThanOrEqual(1)
    if (width < 768) {
      for (const box of await row
        .getByRole('button')
        .evaluateAll(all => all.map(one => one.getBoundingClientRect().toJSON()))) {
        expect(Math.min(box.width, box.height)).toBeGreaterThanOrEqual(44)
      }
    }
    const results = await new AxeBuilder({ page }).include('.pt-news-row').analyze()
    expect(results.violations, JSON.stringify(results.violations, null, 2)).toEqual([])
  })
}

test('the keyboard alone goes from the numbers to the last name', async ({ page }) => {
  const asked = await openNews(page)
  const unfold = page.getByRole('button', { name: 'Voir qui' }).first()
  await unfold.focus()
  await page.keyboard.press('Enter')
  await expect(page.getByRole('button', { name: 'Masquer' })).toBeFocused()
  await expect(page.getByText('Member 50', { exact: true })).toBeVisible()
  for (const pressed of ['Vue (52)', 'Ouverte (30)']) {
    await page.keyboard.press('Tab')
    await expect(page.getByRole('button', { name: pressed })).toBeFocused()
  }
  await page.keyboard.press('Enter')
  await expect(page.getByRole('button', { name: 'Ouverte (30)' })).toHaveAttribute(
    'aria-pressed',
    'true',
  )
  // That of the list just asked for: pressed before, it would go nowhere.
  const more = page.getByRole('button', { name: 'Charger plus' })
  await expect(more).toBeEnabled()
  await more.focus()
  await page.keyboard.press('Enter')
  await expect(page.getByText('Member 52', { exact: true })).toBeVisible()
  expect(asked).toEqual(['show=seen&page=1', 'show=opened&page=1', 'show=opened&page=2'])
})

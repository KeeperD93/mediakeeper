// Quick menu of the portal, under the MediaKeeper logo: on a phone above the page, under any open window,
// and its chat panel above it; with a keyboard, its open menu reachable with Tab.

import { test, expect } from '@playwright/test'
import AxeBuilder from '@axe-core/playwright'
import { jsonResponse } from './_fixtures/api-mocks.js'
import {
  DEFAULT_VIEWER_PROFILE,
  mockAuthenticatedPortal,
  portalTicketsHandlers,
} from './_fixtures/portal-auth-mocks.js'

const stub = (name, match, body) => ({ name, match, handler: jsonResponse(body) })

const chatHandlers = unread => [
  stub('chat-unread', url => url.pathname === '/api/portal/chat/unread', { unread }),
  stub('chat-rooms', url => url.pathname === '/api/portal/chat/rooms', {
    items: [{ id: 1, name: 'General' }],
  }),
  stub('chat-messages', url => /^\/api\/portal\/chat\/rooms\/\d+\/messages$/.test(url.pathname), {
    items: [],
    has_more: false,
    next_cursor: null,
  }),
  stub('chat-mark-read', url => url.pathname === '/api/portal/chat/mark-read', {}),
]

async function openTickets(page, profile = {}, unread = 0, extraOverrides = []) {
  const tracker = await mockAuthenticatedPortal(page, {
    profile: { ...DEFAULT_VIEWER_PROFILE, ...profile },
    pageHandlers: [...portalTicketsHandlers(), ...chatHandlers(unread)],
    extraOverrides,
  })
  await page.goto('/portal/tickets')
  await expect(page.getByRole('heading', { level: 1, name: 'Issues' })).toBeVisible()
  return tracker
}

// What the screen shows at the centre of an element: the floating cluster,
// the chat panel, an open window, or something else.
const layerAt = (page, selector) =>
  page.evaluate(sel => {
    const box = document.querySelector(sel).getBoundingClientRect()
    const hit = document.elementFromPoint(box.left + box.width / 2, box.top + box.height / 2)
    if (hit?.closest('.pt-chat')) return 'chat'
    if (hit?.closest('.pt-fab')) return 'fab'
    if (hit?.closest('.pt-popup-overlay, .pt-bell-popup, .pt-cal-popup')) return 'window'
    if (hit?.closest('.pt-bell-shade')) return 'shade'
    return hit ? hit.tagName : 'nothing'
  }, selector)

test.describe('The quick menu on a phone', () => {
  test.skip(({ isMobile }) => !isMobile, 'phone layout')
  test.use({ viewport: { width: 393, height: 851 } })

  test('sits above the page, its menu included', async ({ page }) => {
    const tracker = await openTickets(page)
    expect(await layerAt(page, '.pt-fab-main')).toBe('fab')

    await page.locator('.pt-fab-main').click()
    const subButtons = page.locator('.pt-fab-btn')
    await expect(subButtons).toHaveCount(2)
    for (let i = 0; i < 2; i++) {
      await expect.poll(() => layerAt(page, `.pt-fab-btn:nth-child(${i + 1})`)).toBe('fab')
    }
    expect(tracker.unexpected).toEqual([])
  })

  test('goes under an open window', async ({ page }) => {
    const tracker = await openTickets(page)
    await page.locator('.ptl-create').click()
    await expect(page.locator('.pt-popup-overlay')).toBeVisible()

    await expect.poll(() => layerAt(page, '.pt-fab-main')).toBe('window')
    expect(tracker.unexpected).toEqual([])
  })

  // The two that open from the top bar, long enough to come down to the button.
  for (const [name, popup, open] of [
    ['bell', '.pt-bell-popup', page => page.locator('.pt-bell').click()],
    [
      'calendar',
      '.pt-cal-popup',
      async page => {
        await page.locator('.pt-avatar-trigger').click()
        await page.locator('.pt-avatar-pop-item', { hasText: 'Calendar' }).click()
      },
    ],
  ]) {
    test(`goes under the ${name}`, async ({ page }) => {
      await page.setViewportSize({ width: 320, height: 568 })
      const ten = line => Array.from({ length: 10 }, (_, i) => line(i + 1))
      const tracker = await openTickets(page, {}, 0, [
        stub('bell-lines', url => url.pathname === '/api/portal/notifications', {
          items: ten(id => ({
            id,
            type: 'awaited_film',
            payload: { tmdb_id: id, media_type: 'movie', title: `Test Movie ${id}` },
            read: true,
            created_at: '2026-01-01T10:00:00Z',
          })),
          next_cursor: null,
          has_more: false,
        }),
        stub('reminders', url => url.pathname === '/api/portal/follows/releases', {
          items: ten(tmdb_id => ({
            tmdb_id,
            media_type: 'movie',
            title: `Test Movie ${tmdb_id}`,
            poster_url: null,
            release_date: null,
            is_out: false,
          })),
          next_cursor: null,
        }),
      ])
      await open(page)
      await expect(page.locator(popup).getByText('Test Movie 10', { exact: false })).toBeAttached()

      await expect.poll(() => layerAt(page, '.pt-fab-main')).toBe('window')
      expect(tracker.unexpected).toEqual([])
    })
  }

  test('closes a short bell before it opens anything over it', async ({ page }) => {
    const tracker = await openTickets(page, {}, 0, [
      stub('bell-lines', url => url.pathname === '/api/portal/notifications', {
        items: [],
        next_cursor: null,
        has_more: false,
      }),
    ])
    await page.locator('.pt-bell').click()
    await expect(page.locator('.pt-bell-popup')).toBeVisible()

    expect(await layerAt(page, '.pt-fab-main')).toBe('shade')
    expect(tracker.unexpected).toEqual([])
  })

  test('opens its chat panel above itself', async ({ page }) => {
    const tracker = await openTickets(page, { chat_enabled: true })
    await page.locator('.pt-fab-main').click()
    await page.getByRole('button', { name: 'Chat', exact: true }).click()
    await expect(page.locator('.pt-chat')).toBeVisible()

    expect(await layerAt(page, '.pt-fab-main')).toBe('chat')
    expect(tracker.unexpected).toEqual([])
  })
})

test.describe('The quick menu with a keyboard', () => {
  test('Tab walks the open menu from its button, top to bottom', async ({ page }) => {
    const tracker = await openTickets(page, { chat_enabled: true }, 3)
    const main = page.locator('.pt-fab-main')
    await expect(main).toHaveAccessibleName('Quick actions, 3 unread messages')

    await main.focus()
    await page.keyboard.press('Enter')
    await expect(main).toHaveAttribute('aria-expanded', 'true')
    const button = (await main.boundingBox()).y
    let previousTop = 0
    for (const name of ['Chat, 3 unread messages', 'Surprise me!', 'Movie night']) {
      await page.keyboard.press('Tab')
      const focused = page.locator(':focus')
      await expect(focused).toHaveAccessibleName(name)
      // The portal's focus ring, not the browser's default one.
      await expect(focused).toHaveCSS('outline-style', 'solid')
      await expect(focused).toHaveCSS('outline-offset', '2px')
      const top = (await focused.boundingBox()).y
      expect(top, `${name} below the previous stop`).toBeGreaterThan(previousTop)
      expect(top, `${name} above the button`).toBeLessThan(button)
      previousTop = top
    }

    const results = await new AxeBuilder({ page })
      .include('.pt-fab')
      .withRules(['button-name', 'aria-allowed-attr', 'aria-valid-attr-value'])
      .analyze()
    expect(results.violations, JSON.stringify(results.violations, null, 2)).toEqual([])
    expect(tracker.unexpected).toEqual([])
  })
})

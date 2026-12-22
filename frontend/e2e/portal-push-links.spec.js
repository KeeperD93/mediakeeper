// Where a notification of the phone leads when what it is about has no page of its own:
// the bell opened over the portal, or the window of an event; and what is said when it can
// no longer be opened. Fictional viewer, every API call mocked.

import { test, expect } from '@playwright/test'
import { jsonResponse } from './_fixtures/api-mocks.js'
import { mockAuthenticatedPortal, portalTicketsHandlers } from './_fixtures/portal-auth-mocks.js'
import { portalHomeHandlers } from './_fixtures/portal-home.js'

const MESSAGE = {
  id: 1,
  type: 'admin_message',
  read: false,
  created_at: '2026-01-01T10:00:00Z',
  payload: { title: 'Test subject', body: 'First line\nSecond line', from_admin: true },
}
const EVENT = {
  id: 3,
  kind: 'private',
  title: 'Test Movie night',
  status: 'scheduled',
  scheduled_at: '2030-01-01T20:00:00Z',
  creator_user_id: 12345,
  creator_label: 'Bob',
  tmdb_ids: [],
  invitations: [],
}

const on = (pathname, body, status) => ({
  name: pathname,
  match: url => url.pathname === pathname,
  handler: jsonResponse(body, status),
})

const arriveOn = async (page, address, handlers) => {
  const tracker = await mockAuthenticatedPortal(page, {
    pageHandlers: [...handlers, ...portalHomeHandlers({ emptyRows: true, instant: true })],
  })
  await page.goto(address)
  return tracker
}

test('opens the bell on what is read there', async ({ page }) => {
  const tracker = await arriveOn(page, '/portal?open=notifications', [
    on('/api/portal/notifications', { items: [MESSAGE], next_cursor: null, has_more: false }),
    on('/api/portal/notifications/read-all', { ok: true }),
  ])

  const panel = page.locator('.pt-bell-popup')
  await expect(panel.locator('.pt-bell-text')).toHaveText('Admin message: "Test subject"')
  await expect(panel.locator('.pt-bell-message')).toHaveText('First line\nSecond line')
  // Placed as when its button opens it: under the top bar, and whole on the screen.
  const box = await panel.boundingBox()
  const bar = await page.locator('.pt-nav').boundingBox()
  expect(box.y).toBeGreaterThan(bar.y + bar.height / 2)
  expect(box.x).toBeGreaterThanOrEqual(0)
  expect(box.x + box.width).toBeLessThanOrEqual(page.viewportSize().width)
  // A reload must not open it again.
  await expect(page).toHaveURL(/\/portal$/)
  expect(tracker.unexpected).toEqual([])
})

test('opens the event it names', async ({ page }) => {
  const tracker = await arriveOn(page, '/portal?open=event&event=3', [
    on('/api/portal/events/rooms/3', EVENT),
  ])

  await expect(page.locator('.pt-evd-title')).toHaveText('Test Movie night')
  await expect(page).toHaveURL(/\/portal$/)
  expect(tracker.unexpected).toEqual([])
})

test('says when the issue can no longer be opened', async ({ page }) => {
  await arriveOn(page, '/portal/tickets/12', [
    ...portalTicketsHandlers(),
    on('/api/portal/tickets/12', { detail: 'ticket_not_found' }, 404),
  ])

  await expect(page.getByRole('alert')).toHaveText('This issue cannot be opened.')
  await page.locator('.ptd-back').click()
  await expect(page).toHaveURL(/\/portal\/tickets$/)
})

test('says when the event can no longer be opened', async ({ page }) => {
  await arriveOn(page, '/portal?open=event&event=3', [
    on('/api/portal/events/rooms/3', { detail: 'not_found' }, 404),
  ])

  await expect(page.locator('.mk-toast-msg')).toHaveText('This event cannot be opened.')
  await expect(page.locator('.pt-evd-overlay')).toHaveCount(0)
})

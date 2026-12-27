// What a task of the scheduler explains stays in front of the rows below it, switched off or not.
// Fictional tasks, every API call mocked.

import { test, expect } from '@playwright/test'
import { jsonResponse, mockApi } from './_fixtures/api-mocks.js'
import { ADMIN_SIGN_IN_ANSWER } from './_fixtures/portal-auth-mocks.js'

const task = (n, enabled) => ({
  key: `task_${n}`,
  label: `Test task ${n}`,
  description:
    'What this fictional task does, in a sentence long enough to cover the row below it.',
  category: 'maintenance',
  enabled,
  interval_sec: 300,
  default_sec: 300,
  last_run: null,
  last_status: 'idle',
  last_error: null,
  run_count: 0,
  progress: null,
  held_back: false,
})
const TASKS = [1, 2, 3, 4].map(n => task(n, n !== 1))

test('the explanation of a task switched off is whole, in front of the next rows', async ({
  page,
}) => {
  await page.addInitScript(() => window.localStorage.setItem('mediakeeper_locale', 'en'))
  await page.emulateMedia({ reducedMotion: 'reduce' })
  const answer = (pathname, body) => ({
    name: pathname,
    match: url => url.pathname === pathname,
    handler: jsonResponse(body),
  })
  await mockApi(page, {
    overrides: [
      answer('/api/auth/me', ADMIN_SIGN_IN_ANSWER),
      answer('/api/portal/auth/me', ADMIN_SIGN_IN_ANSWER),
      answer('/api/scheduler/tasks', TASKS),
      answer('/api/scheduler/caches', []),
      { name: 'backoffice-shell', match: () => true, handler: jsonResponse({ items: [] }) },
    ],
  })
  await page.goto('/settings?tab=scheduler')

  const row = page.locator('.str-row').filter({ hasText: 'Test task 1' })
  await row.getByRole('button', { name: 'More actions' }).click()
  const menu = page.getByRole('dialog', { name: 'Description' })
  await expect(menu).toBeVisible()

  // Whatever is under each of its corners belongs to it, and nothing around it dims it.
  const seen = await menu.evaluate(one => {
    const { left, right, top, bottom } = one.getBoundingClientRect()
    const corners = [left + 8, right - 8].flatMap(x => [top + 8, bottom - 8].map(y => [x, y]))
    let opacity = 1
    for (let node = one; node; node = node.parentElement)
      opacity *= Number(getComputedStyle(node).opacity)
    return {
      inFront: corners.every(([x, y]) => one.contains(document.elementFromPoint(x, y))),
      opacity,
    }
  })
  expect(seen).toEqual({ inFront: true, opacity: 1 })
  // The row itself still looks switched off.
  await expect(row.locator('.str-row-main')).toHaveCSS('opacity', '0.6')
})

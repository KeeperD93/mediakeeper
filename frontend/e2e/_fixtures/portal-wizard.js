// The first-login wizard opening by itself over a portal page, for a fictional viewer
// whose name is free to keep.

import { expect } from '@playwright/test'
import { jsonResponse } from './api-mocks.js'
import {
  DEFAULT_VIEWER_PROFILE,
  mockAuthenticatedPortal,
  portalListsHandlers,
} from './portal-auth-mocks.js'
import { notificationHandlers } from './portal-notifications.js'

const pathHandler = (name, pathname, body) => ({
  name,
  match: url => url.pathname === pathname,
  handler: jsonResponse(body),
})

// The viewer's name is free to keep: not locked, and judged « current » by the live check.
export const WIZARD_HANDLERS = [
  pathHandler('portal-username-state', '/api/portal/profiles/me/username-state', {
    locked: false,
    locked_until: null,
    must_set: false,
    lock_days: 180,
  }),
  pathHandler('portal-check-username', '/api/portal/profiles/me/check-username', {
    available: true,
    reason: 'current',
    exposes_sign_in_name: false,
    locked_until: null,
    suggestions: [],
  }),
]

// Opens the wizard on its welcome, without animations.
export async function openWizard(page, profile = DEFAULT_VIEWER_PROFILE) {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  const tracker = await mockAuthenticatedPortal(page, {
    profile: { ...profile, onboarding_pending: true },
    pageHandlers: [...portalListsHandlers(), ...WIZARD_HANDLERS, ...notificationHandlers()],
  })
  await page.goto('/portal/lists')
  await expect(page.locator('.wz-step--welcome')).toBeVisible()
  return tracker
}

/** « Next », step after step, up to the last one; `onStep(name)` sees each of them. */
export async function walkToDone(page, onStep = async () => {}) {
  const step = page.locator('.wz-step')
  const without = page.locator('.wz-confirm-actions button').last()
  const current = async () => (await step.getAttribute('class')).split('wz-step--').at(-1)
  for (let left = 12; left > 0 && (await current()) !== 'done'; left -= 1) {
    const before = await current()
    await onStep(before)
    await page.locator('.wz-next').click()
    // Notifications blocked by the test browser: « are you sure? », then on without them.
    const moved = page.locator(`.wz-step:not(.wz-step--${before})`)
    await expect(moved.or(without)).toBeVisible()
    if (await without.isVisible()) {
      await onStep(`${before}, not turned on`)
      await without.click()
    }
    await expect(moved).toBeVisible()
  }
  await expect(page.locator('.wz-step--done')).toBeVisible()
  await onStep('done')
}

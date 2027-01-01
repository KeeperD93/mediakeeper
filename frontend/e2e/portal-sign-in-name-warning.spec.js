// A member who types, as their public username, the name they sign in with: told so under
// the field, on the screen of a phone and of a short laptop, and never stopped. Fictional
// member « alice », every API call mocked.

import { test, expect } from '@playwright/test'
import { jsonResponse } from './_fixtures/api-mocks.js'
import {
  DEFAULT_VIEWER_PROFILE,
  mockAuthenticatedPortal,
  portalListsHandlers,
  portalSettingsHandlers,
} from './_fixtures/portal-auth-mocks.js'
import { notificationHandlers } from './_fixtures/portal-notifications.js'

const SCREENS = [
  { width: 375, height: 667 },
  { width: 1366, height: 768 },
]
// « \s »: French keeps the colon with its word by a no-break space.
const WARNING = {
  fr: /C’est aussi votre nom de connexion\s: avec ce pseudo, tous les membres le verront\./,
  en: /This is also your sign-in name: with this username, every member will see it\./,
}
const OWED = { display_name: 'Renard-Bleu-42', display_name_must_set: true }
/** The worst place to type from: the field just above the bar that holds « Save », there from the first letter on. */
const fieldAboveSaveBar = async page => {
  await page.locator('#pt-set-username').fill('Bel')
  await page.locator('.pt-settings-savebar').waitFor()
  await page.evaluate(() => {
    const edges = selector => document.querySelector(selector).getBoundingClientRect()
    window.scrollBy(0, edges('#pt-set-username').bottom - edges('.pt-settings-savebar').top + 4)
  })
}
const PLACES = {
  'the first sign-in': {
    profile: { ...OWED, onboarding_pending: true },
    path: '/portal/lists',
    field: '.wz-input',
    warning: '.wz-msg-warn',
    below: '.wz-foot',
    reach: page => page.locator('.wz-next').click(),
    confirm: '.wz-next',
  },
  'the name window': {
    profile: { ...OWED, onboarding_pending: false },
    path: '/portal/lists',
    field: '.wz-input',
    warning: '.wz-msg-warn',
    below: '.wz-foot',
    confirm: '.wz-next',
  },
  'the settings': {
    profile: { display_name: 'Bella', onboarding_pending: false },
    path: '/portal/settings#identity',
    reach: fieldAboveSaveBar,
    field: '#pt-set-username',
    warning: '.pt-settings-signin-warning',
    below: '.pt-settings-savebar',
    confirm: '.pt-settings-savebar .pt-settings-btn--primary',
  },
}

async function openPortal(page, { profile, path }, language) {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await mockAuthenticatedPortal(page, {
    profile: { ...DEFAULT_VIEWER_PROFILE, ...profile, language },
    pageHandlers: [
      {
        name: 'check-username',
        match: url => url.pathname === '/api/portal/profiles/me/check-username',
        handler: route => {
          const name = new URL(route.request().url()).searchParams.get('name')
          return jsonResponse({
            available: true,
            reason: 'free',
            exposes_sign_in_name: name === 'alice',
            locked_until: null,
            suggestions: [],
          })(route)
        },
      },
      ...portalListsHandlers(),
      ...portalSettingsHandlers(),
      ...notificationHandlers(),
    ],
  })
  await page.goto(path)
}

test.describe('A username that is the sign-in name', () => {
  test.skip(({ isMobile }) => isMobile, 'set sizes')

  for (const [name, place] of Object.entries(PLACES)) {
    for (const screen of SCREENS) {
      for (const [language, words] of Object.entries(WARNING)) {
        test(`is told in ${name}, ${screen.width}px, ${language}`, async ({ page }) => {
          await page.setViewportSize(screen)
          await openPortal(page, place, language)
          const field = page.locator(place.field)
          const warning = page.locator(place.warning)
          await expect(page.locator('.wz, .pt-settings-tabs')).toBeVisible()
          await place.reach?.(page)
          await field.fill('alice')

          await expect(warning).toHaveText(words)
          await expect(field).toHaveAccessibleDescription(words)
          await expect(
            warning.locator('xpath=ancestor-or-self::*[@aria-live="polite"]'),
          ).toHaveCount(1)
          await expect(page.locator(place.confirm)).toBeEnabled()

          // Read whole as soon as it comes, without scrolling, and nothing over it. Boxes
          // scrolled into place end on fractions of a pixel.
          await expect(warning).toBeInViewport({ ratio: 0.95 })
          await expect(field).toBeInViewport({ ratio: 1 })
          const [told, under] = await Promise.all(
            [warning, page.locator(place.below)].map(el => el.boundingBox()),
          )
          expect(told.y + told.height).toBeLessThan(under.y + 1)
          expect(told.x).toBeGreaterThanOrEqual(0)
          expect(told.x + told.width).toBeLessThanOrEqual(screen.width)

          await field.fill('Bruno')
          await expect(warning).toHaveCount(0)
        })
      }
    }
  }
})

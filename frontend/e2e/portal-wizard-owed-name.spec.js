// An administrator past the first-login tour whose own name nobody sees yet: the portal
// asks for the name alone, already filled in, and the keyboard is enough to keep it.
// Fictional administrator, every API call mocked.

import { test, expect } from '@playwright/test'
import { jsonResponse } from './_fixtures/api-mocks.js'
import {
  ADMIN_VIEWER_PROFILE,
  mockAuthenticatedPortal,
  portalListsHandlers,
} from './_fixtures/portal-auth-mocks.js'

const PROFILE = {
  ...ADMIN_VIEWER_PROFILE,
  display_name: 'olivia',
  display_name_must_set: true,
  display_name_changed_at: null,
  onboarding_pending: false,
}
const FREE = { available: true, reason: 'free', locked_until: null, suggestions: [] }
const WORDS = {
  fr: {
    title: 'Comment devons-nous vous appeler',
    sub: 'gardez celui-ci d’un clic',
    keep: 'Garder ce pseudo',
  },
  en: {
    title: 'What should we call you',
    sub: 'keep this one with one click',
    keep: 'Keep this username',
  },
}

for (const [language, words] of Object.entries(WORDS)) {
  test(`asks an administrator who owes a name for it alone, in ${language}`, async ({ page }) => {
    const saves = []
    const profile = { ...PROFILE, language }
    await page.emulateMedia({ reducedMotion: 'reduce' })
    const tracker = await mockAuthenticatedPortal(page, {
      profile,
      pageHandlers: [
        ...portalListsHandlers(),
        {
          name: 'check-username',
          match: url => url.pathname === '/api/portal/profiles/me/check-username',
          handler: jsonResponse(FREE),
        },
        {
          name: 'save-name',
          match: url => url.pathname === '/api/portal/profiles/me',
          handler: route => {
            saves.push([route.request().method(), route.request().postDataJSON()])
            return jsonResponse({ ...profile, display_name_must_set: false })(route)
          },
        },
      ],
    })
    await page.goto('/portal/lists')

    const wizard = page.getByRole('dialog', { name: words.title })
    await expect(wizard.locator('.wz-step--name')).toBeVisible()
    await expect(wizard.locator('input')).toHaveValue('olivia')
    await expect(wizard.locator('.dd-sub')).toContainText(words.sub)
    const keep = wizard.getByRole('button', { name: words.keep })
    await expect(keep).toBeEnabled()
    // The whole button on the screen, on a phone too.
    await expect(keep).toBeInViewport({ ratio: 1 })

    await wizard.locator('input').focus()
    await page.keyboard.press('Tab')
    await expect(keep).toBeFocused()
    await page.keyboard.press('Enter')
    await expect(wizard).toHaveCount(0)
    expect(saves).toEqual([['PUT', { display_name: 'olivia' }]])
    expect(tracker.unexpected).toEqual([])
  })
}

// An administrator whose own name nobody sees yet: the portal asks for the name alone,
// already filled in, and the keyboard is enough to keep it. The sentence names it, and is
// read above the footer on the smallest screens. Fictional administrator, every API call
// mocked.

import { test, expect } from '@playwright/test'
import { jsonResponse } from './_fixtures/api-mocks.js'
import {
  ADMIN_VIEWER_PROFILE,
  mockAuthenticatedPortal,
  portalListsHandlers,
} from './_fixtures/portal-auth-mocks.js'
import { notificationHandlers } from './_fixtures/portal-notifications.js'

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
    sub: 'Gardez « olivia » d’un clic',
    signInName: '« olivia » est aussi votre nom de connexion : si vous le gardez, tous les',
    keep: 'Garder ce pseudo',
  },
  en: {
    title: 'What should we call you',
    sub: 'Keep "olivia" with one click',
    signInName: '"olivia" is also your sign-in name: if you keep it, every member will see it.',
    keep: 'Keep this username',
  },
}
// The narrowest phone, two phones on their side.
const SMALL_SCREENS = [
  { width: 320, height: 568 },
  { width: 568, height: 320 },
  { width: 734, height: 343 },
]

async function openPortal(page, profile, saves = []) {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  const tracker = await mockAuthenticatedPortal(page, {
    profile,
    pageHandlers: [
      ...portalListsHandlers(),
      ...notificationHandlers(),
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
  return tracker
}

for (const [language, words] of Object.entries(WORDS)) {
  test(`asks an administrator who owes a name for it alone, in ${language}`, async ({ page }) => {
    const saves = []
    const profile = { ...PROFILE, language, display_name_is_sign_in_name: true }
    const tracker = await openPortal(page, profile, saves)

    const wizard = page.getByRole('dialog', { name: words.title })
    await expect(wizard.locator('.wz-step--name')).toBeVisible()
    await expect(wizard.locator('input')).toHaveValue('olivia')
    await expect(wizard.locator('.dd-sub')).toContainText(words.signInName)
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

  for (const inTour of [false, true]) {
    const where = inTour ? 'in the tour' : 'alone'
    test(`names what is kept on the smallest screens, ${where}, in ${language}`, async ({
      page,
    }) => {
      const tracker = await openPortal(page, { ...PROFILE, language, onboarding_pending: inTour })
      if (inTour) await page.locator('.wz-next').click()
      await expect(page.locator('.wz-next')).toHaveText(words.keep)
      await expect(page.locator('.wz-next')).toBeEnabled()
      // Heard with the title, where the focus lands (« \s »: French has no-break spaces).
      const title = page.locator('.wz h1')
      await expect(title).toBeFocused()
      const heard = new RegExp(words.sub.replaceAll(' ', '\\s'))
      await expect(title).toHaveAccessibleDescription(heard)

      for (const size of SMALL_SCREENS) {
        await page.setViewportSize(size)
        const [sentence, foot] = await page.evaluate(() =>
          ['.wz .dd-sub', '.wz-foot'].map(s => {
            const { top, bottom } = document.querySelector(s).getBoundingClientRect()
            return { top, bottom }
          }),
        )
        const screen = `${size.width}x${size.height}`
        expect(sentence.top, `${screen}: on the screen`).toBeGreaterThan(0)
        expect(sentence.bottom, `${screen}: above the footer`).toBeLessThan(foot.top)
      }
      await expect(page.locator('.wz .dd-sub')).toContainText(words.sub)
      expect(tracker.unexpected).toEqual([])
    })
  }
}

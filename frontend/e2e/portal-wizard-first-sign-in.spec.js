// The first-login wizard after a real first sign-in, from the form: shown once per account,
// every step must read right in both languages. No text key left raw, nothing « undefined »,
// and a language picked then given up leaves the portal in the instance's. Fictional
// member, every API call mocked.

import { test, expect } from '@playwright/test'
import { jsonResponse, mockApi } from './_fixtures/api-mocks.js'
import {
  DEFAULT_VIEWER_PROFILE,
  portalLayoutHandlers,
  signInAnswer,
} from './_fixtures/portal-auth-mocks.js'
import { portalHomeHandlers } from './_fixtures/portal-home.js'
import { notificationHandlers } from './_fixtures/portal-notifications.js'
import { WIZARD_HANDLERS, walkToDone } from './_fixtures/portal-wizard.js'

const STEPS = [
  'welcome',
  'name',
  'language',
  'visibility',
  'features',
  'progress',
  'help',
  'expiry',
  'notifications',
  'notifications, not turned on',
  'genres',
  'avatar',
  'done',
]
// A key, a value or a placeholder the page failed to turn into words.
const RAW = /\b(portal|common|login)\.[\w.]+|undefined|\[object|\{\w+\}|\bNaN\b|\bnull\b/

// What the wizard says, to the eye and to a screen reader.
const spoken = page =>
  page.locator('.wz').evaluate(wizard => {
    const said = [...wizard.querySelectorAll('[aria-label], [placeholder], [alt], [title]')]
    const attributes = said.flatMap(el =>
      ['aria-label', 'placeholder', 'alt', 'title'].map(name => el.getAttribute(name) ?? ''),
    )
    return [wizard.textContent, ...attributes].join('\n')
  })

const on = (pathname, handler) => ({
  name: pathname,
  match: url => url.pathname === pathname,
  handler,
})

async function signInForTheFirstTime(page, instanceLanguage) {
  const profile = {
    ...DEFAULT_VIEWER_PROFILE,
    display_name: 'Alice',
    display_name_must_set: true,
    onboarding_pending: true,
    language: null,
    instance_language: instanceLanguage,
    effective_language: instanceLanguage,
  }
  let signedIn = false
  // The page speaks the language the browser asks for before anybody signs in.
  await page.addInitScript(l => localStorage.setItem('mediakeeper_locale', l), instanceLanguage)
  await page.emulateMedia({ reducedMotion: 'reduce' })
  const tracker = await mockApi(page, {
    overrides: [
      on('/api/auth/portal-login', route => {
        signedIn = true
        return jsonResponse(signInAnswer(profile))(route)
      }),
      on('/api/portal/auth/me', route =>
        signedIn
          ? jsonResponse({ profile, unread_news_count: 0 })(route)
          : jsonResponse({ detail: 'not_authenticated' }, 401)(route),
      ),
      ...WIZARD_HANDLERS,
      ...notificationHandlers(),
      ...portalLayoutHandlers({ profile }),
      ...portalHomeHandlers({ emptyRows: true, instant: true }),
    ],
  })
  await page.goto('/login')
  await page.locator('input[autocomplete="username"]').fill('alice')
  await page.locator('input[type="password"]').fill('not-a-real-password')
  await page.locator('button.login-submit').click()
  await expect(page.locator('.wz-step--welcome')).toBeVisible()
  return tracker
}

const NAMED = { fr: 'français', en: 'English' }

for (const language of ['fr', 'en']) {
  test(`reads right from the first step to the last, in ${language}`, async ({ page }) => {
    const tracker = await signInForTheFirstTime(page, language)
    const option = (step, place) => page.locator(`.wz-step--${step} .wz-opts label`).nth(place)
    const seen = []

    await walkToDone(page, async step => {
      seen.push(step)
      await expect(page.locator('html')).toHaveAttribute('lang', language)
      expect(await spoken(page), step).not.toMatch(RAW)
      if (step === 'name') {
        await page.locator('.wz-step--name input').fill('Alice')
        await expect(page.locator('.wz-next')).toBeEnabled()
        expect(await spoken(page), 'a free name').not.toMatch(RAW)
      }
      if (step === 'language') {
        await expect(option(step, 0)).toContainText(NAMED[language])
        // The other language, then back to the default one.
        await option(step, language === 'fr' ? 2 : 1).click()
        await page.locator('.wz-next').click()
        await expect(page.locator('html')).toHaveAttribute('lang', language === 'fr' ? 'en' : 'fr')
        await page.locator('.wz-foot button').first().click()
        await option(step, 0).click()
      }
      // What only shows once picked.
      if (step === 'visibility' || step === 'avatar') {
        await option(step, 1).click()
        expect(await spoken(page), `${step}, second choice`).not.toMatch(RAW)
        await option(step, 0).click()
      }
    })

    expect(seen).toEqual(STEPS)
    await expect(page.locator('.wz-recap')).toContainText(NAMED[language])
    expect(tracker.unexpected).toEqual([])
  })
}

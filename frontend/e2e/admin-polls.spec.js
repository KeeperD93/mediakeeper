// The polls of the administration, in the news tab: written, refused, launched, then read.
// Fictional answers, every API call mocked.

import { test, expect } from '@playwright/test'
import AxeBuilder from '@axe-core/playwright'
import { jsonResponse, mockApi } from './_fixtures/api-mocks.js'
import { ADMIN_SIGN_IN_ANSWER } from './_fixtures/portal-auth-mocks.js'
import { aPoll } from './_fixtures/portal-polls.js'

const managed = (id, changes) =>
  aPoll({ id, audience: 'everyone', result_days: 7, can_be_corrected: true, ...changes })

/** Opens the tab. `refusals`: what the server says of each creation, in turn, before it takes one. */
async function openPolls(page, { open = [], refusals = [] } = {}) {
  await page.addInitScript(() => window.localStorage.setItem('mediakeeper_locale', 'fr'))
  await page.emulateMedia({ reducedMotion: 'reduce' })
  const sent = []
  const refused = [...refusals]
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
        name: 'polls-create',
        match: (url, request) =>
          url.pathname === '/api/portal/polls' && request.method() === 'POST',
        handler: (route, request) => {
          sent.push(request.postDataJSON())
          const detail = refused.shift()
          if (detail) return jsonResponse({ detail }, 409)(route)
          open.unshift(managed(9, { question: sent.at(-1).question, votes: [0, 0], voters: 0 }))
          return jsonResponse({ id: 9 })(route)
        },
      },
      {
        name: 'polls-list',
        match: url => url.pathname === '/api/portal/polls/admin',
        handler: route =>
          jsonResponse({
            open,
            items: [],
            next_cursor: null,
            audiences: { everyone: 12, staff: 3, admins: 1, moderators: 2 },
          })(route),
      },
      {
        name: 'poll-names',
        match: url => /^\/api\/portal\/polls\/\d+\/answers$/.test(url.pathname),
        handler: jsonResponse({ total: 2, items: [{ name: 'Alice' }, { name: 'Bob' }] }),
      },
      // The rest of the backoffice around it: counters and alerts, with nothing to say.
      {
        name: 'backoffice-shell',
        match: url => !url.pathname.startsWith('/api/portal/polls'),
        handler: jsonResponse({ items: [] }),
      },
    ],
  })
  await page.goto('/admin/portal?tab=news')
  await page.getByRole('tab', { name: 'Sondages' }).click()
  await expect(page.getByRole('heading', { name: 'Sondages ouverts' })).toBeVisible()
  return sent
}

async function expectNoViolation(page, area) {
  const results = await new AxeBuilder({ page }).include(area).analyze()
  expect(results.violations, JSON.stringify(results.violations, null, 2)).toEqual([])
}

test('a refused poll keeps everything written, then goes through', async ({ page }) => {
  const sent = await openPolls(page, { refusals: ['poll_already_open'] })
  await page.getByRole('button', { name: 'Créer un sondage' }).click()
  const dialog = page.getByRole('dialog', { name: 'Créer un sondage' })
  await expectNoViolation(page, '[role=dialog]')
  await dialog.getByLabel('Question').fill('Which movie?')
  await dialog.getByRole('textbox', { name: 'Réponse 1' }).fill('Comedy')
  await dialog.getByRole('textbox', { name: 'Réponse 2' }).fill('Drama')
  await dialog.getByLabel(/^Anonyme/).check()

  const launch = dialog.getByRole('button', { name: 'Lancer le sondage' })
  await launch.click()
  await expect(dialog.getByRole('alert')).toHaveText(
    'La même question est déjà ouverte aux mêmes personnes.',
  )
  await expect(dialog.getByRole('textbox', { name: 'Réponse 2' })).toHaveValue('Drama')

  await launch.click()
  await expect(dialog).toBeHidden()
  await expect(page.getByRole('heading', { name: 'Which movie?' })).toBeVisible()
  expect(sent).toHaveLength(2)
  expect(sent[1]).toEqual(sent[0])
  expect(sent[1]).toMatchObject({
    anonymous: true,
    names_visible: false,
    options: ['Comedy', 'Drama'],
  })
})

test('Escape on a poll half written asks before it is lost', async ({ page }) => {
  await openPolls(page)
  await page.getByRole('button', { name: 'Créer un sondage' }).click()
  await page.getByLabel('Question').fill('Which movie?')
  await page.keyboard.press('Escape')
  const question = page.getByRole('dialog', { name: 'Fermer sans enregistrer ?' })
  await question.getByRole('button', { name: 'Continuer' }).click()
  await expect(page.getByLabel('Question')).toHaveValue('Which movie?')
  await page.keyboard.press('Escape')
  await question.getByRole('button', { name: 'Fermer' }).click()
  await expect(page.getByLabel('Question')).toBeHidden()
  await expect(page.getByRole('button', { name: 'Créer un sondage' })).toBeFocused()
})

test('the results unfold the names, and nothing spills out of a phone', async ({ page }) => {
  const long = {
    question: 'Which movie do you want for the evening of Saturday? '.repeat(3).trim(),
  }
  await openPolls(page, { open: [managed(3, long)] })
  await page.getByRole('button', { name: 'Voir les résultats' }).click()
  const comedy = page.getByRole('button', { name: /^Comedy/ })
  await comedy.click()
  await expect(comedy).toHaveAttribute('aria-expanded', 'true')
  await expect(page.getByText('Alice', { exact: true })).toBeVisible()
  await expectNoViolation(page, '.apl')
  const spill = await page.evaluate(() => {
    const root = document.querySelector('.apl')
    return root.scrollWidth - root.clientWidth
  })
  expect(spill).toBe(0)
})

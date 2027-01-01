// A news item of the administration, from the first word to its publication: a window closed
// by accident, a page reloaded, and the text is still there.
// Fictional news, every API call mocked.

import { test, expect } from '@playwright/test'
import AxeBuilder from '@axe-core/playwright'
import { jsonResponse, mockApi } from './_fixtures/api-mocks.js'
import { ADMIN_SIGN_IN_ANSWER } from './_fixtures/portal-auth-mocks.js'

/** Opens the news tab on `items`, and returns what the server was sent. */
async function openNews(page, items = []) {
  await page.addInitScript(() => window.localStorage.setItem('mediakeeper_locale', 'fr'))
  await page.emulateMedia({ reducedMotion: 'reduce' })
  const sent = []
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
        name: 'news-create',
        match: (url, request) => url.pathname === '/api/portal/news' && request.method() === 'POST',
        handler: (route, request) => {
          sent.push(request.postDataJSON())
          items.unshift({ ...sent.at(-1), id: 9, created_at: '2027-01-01T10:00:00Z' })
          return jsonResponse({ success: true, id: 9 })(route)
        },
      },
      {
        name: 'news-list',
        match: url => url.pathname === '/api/portal/news/admin',
        handler: route => jsonResponse({ items, next_cursor: null, has_more: false })(route),
      },
      // The rest of the backoffice around it: counters and alerts, with nothing to say.
      {
        name: 'backoffice-shell',
        match: url => !url.pathname.startsWith('/api/portal/news'),
        handler: jsonResponse({ items: [] }),
      },
    ],
  })
  await page.goto('/admin/portal?tab=news')
  await expect(page.getByRole('button', { name: 'Nouvelle actualité' })).toBeVisible()
  return sent
}

const openForm = async page => {
  await page.getByRole('button', { name: 'Nouvelle actualité' }).click()
  const dialog = page.getByRole('dialog', { name: 'Nouvelle actualité' })
  await expect(dialog).toBeVisible()
  return dialog
}

test('a news item closed by accident is found again, then published', async ({ page }) => {
  const sent = await openNews(page)
  let dialog = await openForm(page)
  await dialog.getByLabel('Titre').fill('Happy new year')
  await dialog.getByLabel('Contenu').fill('Hello everyone.')

  // A click beside the window, where it used to close.
  await page.mouse.click(4, 4)
  await expect(dialog).toBeVisible()
  await dialog.getByRole('button', { name: 'Fermer' }).click()
  await expect(dialog).toBeHidden()

  await page.reload()
  dialog = await openForm(page)
  await expect(dialog.getByRole('status')).toContainText(/Brouillon du .+ retrouvé\./)
  await expect(dialog.getByLabel('Titre')).toHaveValue('Happy new year')
  await expect(dialog.getByLabel('Contenu')).toHaveValue('Hello everyone.')
  const results = await new AxeBuilder({ page }).include('[role=dialog]').analyze()
  expect(results.violations, JSON.stringify(results.violations, null, 2)).toEqual([])

  await dialog.getByRole('button', { name: 'Enregistrer' }).click()
  await expect(dialog).toBeHidden()
  await expect(page.getByText('Happy new year')).toBeVisible()
  expect(sent).toHaveLength(1)
  expect(sent[0]).toMatchObject({ title: 'Happy new year', content: 'Hello everyone.' })

  dialog = await openForm(page)
  await expect(dialog.getByLabel('Titre')).toHaveValue('')
  await expect(dialog.getByRole('status')).toBeHidden()
})

test('a draft is thrown away only once that is confirmed', async ({ page }) => {
  await openNews(page)
  let dialog = await openForm(page)
  await dialog.getByLabel('Titre').fill('Happy new year')
  await page.keyboard.press('Escape')
  await expect(dialog).toBeHidden()

  dialog = await openForm(page)
  await dialog.getByRole('button', { name: 'Repartir de zéro' }).click()
  const question = page.getByRole('dialog', { name: 'Effacer ce brouillon ?' })
  await question.getByRole('button', { name: 'Garder le brouillon' }).click()
  await expect(dialog.getByLabel('Titre')).toHaveValue('Happy new year')

  await dialog.getByRole('button', { name: 'Repartir de zéro' }).click()
  await question.getByRole('button', { name: 'Effacer le brouillon' }).click()
  await expect(dialog.getByLabel('Titre')).toHaveValue('')
  await expect(dialog).toBeFocused()
})

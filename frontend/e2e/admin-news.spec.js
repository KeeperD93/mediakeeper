// A news item of the administration, from the first word to its publication: a window closed
// by accident, a page reloaded, and the text is still there.
// Fictional news, every API call mocked.

import { test, expect } from '@playwright/test'
import AxeBuilder from '@axe-core/playwright'
import { jsonResponse, mockApi } from './_fixtures/api-mocks.js'
import { ADMIN_SIGN_IN_ANSWER } from './_fixtures/portal-auth-mocks.js'

// On WebKit, once the worker of the app is there, a page sends its requests past the mocks.
test.use({ serviceWorkers: 'block' })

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
        name: 'news-preview',
        match: url => url.pathname === '/api/portal/news/preview',
        handler: jsonResponse({ content: '<p>As published</p>' }),
      },
      {
        name: 'news-list',
        match: url => url.pathname === '/api/portal/news/admin',
        handler: (route, request) => {
          const isPast = new URL(request.url()).searchParams.get('past') === 'true'
          const page = { items: isPast ? [] : items, next_cursor: null, has_more: false }
          return jsonResponse(page)(route)
        },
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
  const text = dialog.getByRole('textbox', { name: 'Contenu' })
  // A tool gives the focus back to the text on the next frame: nobody types faster.
  const use = async tool => {
    await dialog.getByTitle(tool).click()
    await expect(text).toBeFocused()
  }
  await text.click()
  await page.keyboard.type('Hello ')
  await use('Gras')
  await page.keyboard.type('everyone')
  await use('Gras')
  await page.keyboard.type('.')
  await page.keyboard.press('Enter')
  await use('Liste à puces')
  await page.keyboard.type('First line')

  // A click beside the window, where it used to close.
  await page.mouse.click(4, 4)
  await expect(dialog).toBeVisible()
  await dialog.getByRole('button', { name: 'Fermer' }).click()
  await expect(dialog).toBeHidden()

  await page.reload()
  dialog = await openForm(page)
  await expect(dialog.getByRole('status')).toContainText(/Brouillon du .+ retrouvé\./)
  await expect(dialog.getByLabel('Titre')).toHaveValue('Happy new year')
  await expect(dialog.getByRole('textbox', { name: 'Contenu' })).toContainText('Hello everyone.')
  const results = await new AxeBuilder({ page }).include('[role=dialog]').analyze()
  expect(results.violations, JSON.stringify(results.violations, null, 2)).toEqual([])

  // The preview is the server's: here it gives back a word of its own.
  await dialog.getByRole('button', { name: 'Aperçu' }).click()
  await expect(dialog.locator('.dd-news')).toContainText('As published')
  await expect(dialog.locator('.ddc-news')).toContainText('As published')
  await dialog.getByRole('button', { name: 'Retour' }).click()
  await expect(dialog.getByRole('textbox', { name: 'Contenu' })).toContainText('First line')

  await dialog.getByRole('button', { name: 'Enregistrer' }).click()
  await expect(dialog).toBeHidden()
  await expect(page.getByText('Happy new year')).toBeVisible()
  expect(sent).toHaveLength(1)
  expect(sent[0]).toMatchObject({
    title: 'Happy new year',
    content: '<p>Hello <strong>everyone</strong>.</p><ul><li><p>First line</p></li></ul>',
  })

  dialog = await openForm(page)
  await expect(dialog.getByLabel('Titre')).toHaveValue('')
  await expect(dialog.getByRole('status')).toBeHidden()
})

test('the keyboard stays on what it pressed while the server answers', async ({ page }) => {
  await openNews(page)
  const dialog = await openForm(page)
  await dialog.getByLabel('Titre').fill('Happy new year')
  const answers = []
  const waitFor = async path => {
    await page.route(`**${path}`, route => answers.push(() => route.abort()))
  }
  await waitFor('/api/portal/news/preview')
  await waitFor('/api/portal/news')

  for (const name of ['Aperçu', 'Enregistrer']) {
    const button = dialog.getByRole('button', { name })
    await button.focus()
    await page.keyboard.press('Enter')
    await expect.poll(() => answers.length).toBe(1)
    await expect(button).toBeFocused()
    await expect(button).toHaveAttribute('aria-disabled', 'true')
    // Pressed again meanwhile: still one request.
    await page.keyboard.press('Enter')
    await page.keyboard.press('Tab')
    expect(await dialog.evaluate(one => one.contains(document.activeElement))).toBe(true)
    await button.focus()
    expect(answers).toHaveLength(1)
    await answers.pop()()
    await expect(dialog.getByRole('alert')).toBeVisible()
    await expect(button).toBeFocused()
    await expect(button).toHaveAttribute('aria-disabled', 'false')
  }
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

test('a text published from another tab is no draft any more', async ({ page, context }) => {
  await openNews(page)
  let dialog = await openForm(page)
  await dialog.getByLabel('Titre').fill('Happy new year')
  await expect(dialog.getByText(/Brouillon enregistré/)).toBeVisible()

  const other = await context.newPage()
  await openNews(other)
  dialog = await openForm(other)
  await expect(dialog.getByLabel('Titre')).toHaveValue('Happy new year')
  await dialog.getByRole('button', { name: 'Enregistrer' }).click()
  await expect(dialog).toBeHidden()

  await expect(page.getByText(/Brouillon enregistré/)).toBeHidden()
  await page.goto('about:blank')
  dialog = await openForm(other)
  await expect(dialog.getByLabel('Titre')).toHaveValue('')
})

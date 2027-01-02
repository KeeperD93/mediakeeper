// The Duplicates page says which file stays and which goes, before anything is deleted.
// Fictional titles, every API call mocked.

import { test, expect } from '@playwright/test'
import AxeBuilder from '@axe-core/playwright'
import { jsonResponse, mockApi } from './_fixtures/api-mocks.js'
import { ADMIN_SIGN_IN_ANSWER } from './_fixtures/portal-auth-mocks.js'

const file = (folder, resolution, height, gigabytes, audio) => ({
  path: `/media/${folder}/Test Movie (2000)/Test Movie (2000).mkv`,
  name: 'Test Movie (2000).mkv',
  resolution,
  height,
  codec: 'HEVC',
  size_bytes: gigabytes * 1024 ** 3,
  bitrate: gigabytes * 1e6,
  duration_s: 7200,
  version: 0,
  episodes: '',
  audio,
  subtitles: ['eng', 'fre', 'ger', 'spa', 'ita'],
  shared: false,
})
const TITLE = {
  id: 'm1',
  title: 'Test Movie',
  year: '2000',
  poster: '',
  copies: 2,
  differs_by: null,
  sources: [
    file('Movies 4K', '4K', 2160, 40, ['eng']),
    file('Movies', '1080p', 1080, 9, ['eng', 'fre']),
  ],
}

async function openPage(page, rules = []) {
  await page.addInitScript(() => window.localStorage.setItem('mediakeeper_locale', 'en'))
  await page.emulateMedia({ reducedMotion: 'reduce' })
  const deletions = []
  let held = rules
  const history = []
  let trash = []
  const settings = { on: true, days: 30 }
  const note = (action, { title, name, size }) =>
    history.unshift({
      id: history.length + 1,
      created_at: '2026-01-01T12:00:00+00:00',
      title,
      filename: name,
      size_bytes: size,
      action,
    })
  // What leaves the trash, either way.
  const takeOut = action => request => ({
    results: request.postDataJSON().ids.map(id => {
      const entry = trash.find(one => one.id === id)
      trash = trash.filter(one => one !== entry)
      note(action, entry)
      return { success: true, name: entry.name }
    }),
  })
  const answer = (pathname, body) => ({
    name: pathname,
    match: url => url.pathname === pathname,
    handler: route =>
      jsonResponse(typeof body === 'function' ? body(route.request()) : body)(route),
  })
  await mockApi(page, {
    overrides: [
      answer('/api/auth/me', ADMIN_SIGN_IN_ANSWER),
      answer('/api/portal/auth/me', ADMIN_SIGN_IN_ANSWER),
      answer('/api/duplicates', [TITLE]),
      answer('/api/duplicates/ignored', []),
      answer('/api/duplicates/rules', request => {
        if (request.method() === 'PUT') held = request.postDataJSON().rules
        return { rules: held }
      }),
      answer('/api/duplicates/history', () => ({
        items: history,
        next_cursor: null,
        has_more: false,
      })),
      answer('/api/duplicates/history/stats', { total_deleted: 0, total_bytes_freed: 0 }),
      answer('/api/duplicates/delete', request => {
        const { copies, for_good } = request.postDataJSON()
        deletions.push(...copies)
        for (const { title, path, size_bytes } of copies) {
          const [, , media, folder, name] = path.split('/')
          const entry = {
            id: String(trash.length).padStart(32, '0'),
            state: 'here',
            title,
            name,
            folder,
            media_folder: `/media/${media}`,
            size: size_bytes,
            at: 1_767_268_800,
            left: settings.days,
            replaced: true,
          }
          if (!for_good) trash.unshift(entry)
          note(for_good ? 'deleted' : 'trashed', entry)
        }
        return { results: copies.map(() => ({ success: true })) }
      }),
      answer('/api/duplicates/trash', () => ({ items: trash, silent: [], task: null })),
      answer('/api/duplicates/trash/settings', settings),
      answer('/api/duplicates/trash/restore', takeOut('restored')),
      answer('/api/duplicates/trash/delete', takeOut('deleted')),
      { name: 'backoffice-shell', match: () => true, handler: jsonResponse({ items: [] }) },
    ],
  })
  await page.goto('/duplicates')
  await expect(page.getByRole('heading', { name: 'Test Movie' })).toBeVisible()
  return { deletions }
}

const fits = one => one.evaluate(el => el.scrollWidth <= el.clientWidth)

test('keeping a file names it, and the one that goes, in full', async ({ page }) => {
  const { deletions } = await openPage(page)
  const rows = page.locator('.doub-source')
  await expect(rows.first()).toContainText('Movies 4K/Test Movie (2000)/Test Movie (2000).mkv')
  await expect(rows.last()).toContainText('Audio: English, French')
  await expect(rows.last()).toContainText('Subtitles: English, French, German +2')
  for (const name of await page.locator('.doub-filename').all()) expect(await fits(name)).toBe(true)

  await rows.first().getByRole('button', { name: 'Keep' }).click()
  const question = page.getByRole('dialog')
  const lines = question.getByRole('listitem')
  await expect(lines).toHaveText([
    'Keep: Movies 4K/Test Movie (2000)/Test Movie (2000).mkv · 4K · 40 GB',
    'To the trash: Movies/Test Movie (2000)/Test Movie (2000).mkv · 1080p · 9 GB',
  ])
  await expect(question).toContainText('no version kept speaks this language: French.')
  expect(await fits(question.locator('.mk-confirm-panel'))).toBe(true)

  await question.getByRole('button', { name: 'Move to the trash' }).click()
  await expect(page.getByText('1 version moved to the trash')).toBeVisible()
  expect(deletions.map(copy => copy.path)).toEqual([TITLE.sources[1].path])

  // What was just deleted is in the history, without reloading the page.
  await expect(page.locator('.tab-panel').nth(2)).toContainText('Test Movie (2000).mkv')
})

test('a rule changed is the one found when coming back', async ({ page }) => {
  await openPage(page)
  await page.goto('/duplicates?tab=rules')
  await page.getByRole('button', { name: '+ Add a rule' }).click()
  await page.getByRole('combobox').selectOption({ label: 'Preferred codec' })
  const codec = page.getByPlaceholder('ex: HEVC')
  await codec.fill('AV1')
  await codec.press('Tab')

  await page.reload()
  await expect(page.getByRole('combobox')).toHaveValue('codec')
  await expect(codec).toHaveValue('AV1')
})

test('a rule leaves the only version in a language', async ({ page }) => {
  await openPage(page, [{ field: 'keep_largest', value: '' }])

  await expect(page.getByRole('button', { name: 'Apply rules (0)' })).toBeDisabled()
})

test('a file goes to the trash, then comes back', async ({ page }) => {
  await openPage(page)
  await page.locator('.doub-source').last().getByRole('button', { name: 'Delete' }).click()
  const question = page.getByRole('dialog')
  await expect(question).toContainText(
    'In the trash for 30 days. The space is only freed afterwards.',
  )
  // From the keyboard alone: the box changes what the button does.
  const box = question.getByRole('checkbox', { name: 'Delete right away' })
  await box.press('Space')
  await expect(question.getByRole('button', { name: 'Delete', exact: true })).toBeVisible()
  await box.press('Space')
  await question.getByRole('button', { name: 'Move to the trash' }).press('Enter')
  await expect(page.getByText('File moved to the trash')).toBeVisible()
  await expect(page.locator('.doub-kpi').last()).toContainText('9 GB')

  await page.evaluate(() => {
    window.history.pushState({}, '', '/duplicates?tab=trash')
    window.dispatchEvent(new PopStateEvent('popstate'))
  })
  const row = page.locator('.trash-row')
  await expect(row).toContainText('Test Movie (2000)/Test Movie (2000).mkv')
  await expect(row).toContainText('Will be deleted in 30 days')
  expect(await fits(row)).toBe(true)
  // Its colours are read once the tab has faded in.
  await page.evaluate(() => Promise.all(document.getAnimations().map(({ finished }) => finished)))
  const { violations } = await new AxeBuilder({ page }).include('.trash-list').analyze()
  expect(violations, JSON.stringify(violations, null, 2)).toEqual([])
  const { width } = page.viewportSize()
  // Rounded: a place between two pixels takes a hair off.
  for (const button of await row.getByRole('button').all())
    if (width < 768) expect(Math.round((await button.boundingBox()).height)).toBeGreaterThan(43)

  await row.getByRole('button', { name: 'Put back: Test Movie' }).click()
  await expect(page.getByText('Test Movie (2000).mkv: put back')).toBeVisible()
  await expect(page.getByText('The trash is empty')).toBeVisible()
})

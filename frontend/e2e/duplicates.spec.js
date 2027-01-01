// The Duplicates page says which file stays and which goes, before anything is deleted.
// Fictional titles, every API call mocked.

import { test, expect } from '@playwright/test'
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
        const { copies } = request.postDataJSON()
        deletions.push(...copies)
        for (const { title, path, size_bytes } of copies)
          history.unshift({
            id: history.length + 1,
            created_at: '2026-01-01T12:00:00+00:00',
            title,
            filename: path.split('/').pop(),
            size_bytes,
            action: 'deleted',
          })
        return { results: copies.map(() => ({ success: true })) }
      }),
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
    'Delete: Movies/Test Movie (2000)/Test Movie (2000).mkv · 1080p · 9 GB',
  ])
  await expect(question).toContainText('no version kept speaks this language: French.')
  expect(await fits(question.locator('.mk-confirm-panel'))).toBe(true)

  await question.getByRole('button', { name: 'Delete 1 version' }).click()
  await expect(page.getByText('1 version deleted')).toBeVisible()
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

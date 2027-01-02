// A restore replaces settings at once and for good: the page asks first, for a backup of the list as
// for a file. Without a folder, it says what to add. Fictional backup, every API call mocked.

import { Buffer } from 'node:buffer'
import { test, expect } from '@playwright/test'
import { jsonResponse, mockApi } from './_fixtures/api-mocks.js'
import { ADMIN_SIGN_IN_ANSWER } from './_fixtures/portal-auth-mocks.js'

const INFO = {
  backup_dir: '/srv/backups',
  backup_dir_locked: true,
  retention_days: 30,
  keep_last_complete: true,
  backups: [
    {
      filename: 'mediakeeper_backup_20270101_081300.zip',
      size_bytes: 12345678,
      created_at: '2027-01-01T08:13:00Z',
      label: '',
      components: { settings: true, preferences: true, scheduler: true, pg_dump: true },
    },
  ],
}

async function openBackups(page, info) {
  const sent = []
  const answer = (pathname, handler) => ({
    name: pathname,
    match: url => url.pathname === pathname,
    handler,
  })
  await page.addInitScript(() => window.localStorage.setItem('mediakeeper_locale', 'en'))
  await mockApi(page, {
    overrides: [
      answer('/api/auth/me', jsonResponse(ADMIN_SIGN_IN_ANSWER)),
      answer('/api/portal/auth/me', jsonResponse(ADMIN_SIGN_IN_ANSWER)),
      answer('/api/backup/info', info),
      {
        name: 'restores',
        match: url => /^\/api\/backup\/(upload-)?restore/.test(url.pathname),
        handler: (route, ...rest) => {
          sent.push(new URL(route.request().url()).pathname)
          return jsonResponse({ results: { settings: 'ok' } })(route, ...rest)
        },
      },
      { name: 'backoffice-shell', match: () => true, handler: jsonResponse({ items: [] }) },
    ],
  })
  await page.goto('/settings?tab=backup')
  return sent
}

test('a restore says what it replaces before it replaces anything', async ({ page }) => {
  const sent = await openBackups(page, jsonResponse(INFO))

  await page.getByTitle('Restore').click()
  const question = page.getByRole('dialog')
  await expect(question).toContainText('2027')
  await expect(question).toContainText('The database (members, requests, history) is not restored')
  await expect(question.getByRole('listitem')).toHaveCount(3)
  await question.getByRole('button', { name: 'Restore' }).click()
  await expect.poll(() => sent).toEqual(['/api/backup/restore'])
})

test('a file chosen by mistake replaces nothing', async ({ page }) => {
  const sent = await openBackups(page, jsonResponse(INFO))
  const file = { name: 'settings.json', mimeType: 'application/json', buffer: Buffer.from('{}') }
  const input = page.locator('input[type="file"]')

  await input.setInputFiles(file)
  await expect(page.getByRole('dialog')).toContainText('settings.json')
  await page.getByRole('button', { name: 'Cancel' }).click()
  await expect(page.getByRole('dialog')).toBeHidden()
  expect(sent).toEqual([])

  // The same file again: the page asks again. A question that follows another one takes a click
  // only after a moment.
  await input.setInputFiles(file)
  const restore = page.getByRole('dialog').getByRole('button', { name: 'Restore' })
  await expect(async () => {
    await restore.click({ timeout: 500 })
    await expect(restore).toBeHidden({ timeout: 200 })
  }).toPass()
  await expect.poll(() => sent).toEqual(['/api/backup/upload-restore-json'])
})

test('without a folder, the page says what to add to the installation', async ({ page }) => {
  await openBackups(page, jsonResponse({ detail: 'backup_directory_missing' }, 409))

  await expect(page.getByRole('alert').filter({ hasText: 'BACKUP_PATH' })).toBeVisible()
})

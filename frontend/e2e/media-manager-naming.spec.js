// The configuration of the media manager: how files are named, the same as in its new version.
// Fictional titles, every API call mocked.

import { test, expect } from '@playwright/test'
import { jsonResponse, mockApi } from './_fixtures/api-mocks.js'
import { ADMIN_SIGN_IN_ANSWER } from './_fixtures/portal-auth-mocks.js'

const NAMING = {
  language: '',
  digits: 2,
  series: '{title} - S{season}E{episode} - {name}',
  movie: '{title} ({year})',
  rules: [],
  saved: [],
}

async function openPage(page, saved) {
  await page.addInitScript(() => {
    window.localStorage.setItem('mediakeeper_locale', 'en')
    // What an earlier version had kept here.
    const rules = [{ id: 1, from: 'x265', to: '', type: 'replace', flags: '', enabled: true }]
    if (!window.sessionStorage.getItem('kept')) {
      window.localStorage.setItem('mk_custom_rules', JSON.stringify(rules))
      window.sessionStorage.setItem('kept', '1')
    }
  })
  let naming = NAMING
  const answer = (pathname, handler) => ({
    name: pathname,
    match: url => decodeURIComponent(url.pathname) === pathname,
    handler,
  })
  await mockApi(page, {
    overrides: [
      answer('/api/auth/me', jsonResponse(ADMIN_SIGN_IN_ANSWER)),
      answer('/api/portal/auth/me', jsonResponse(ADMIN_SIGN_IN_ANSWER)),
      answer(
        '/api/media/categories',
        jsonResponse([{ key: 'dl', label: 'Downloads', path: '/d' }]),
      ),
      answer('/api/media/naming', route => {
        if (route.request().method() === 'PUT') {
          naming = route.request().postDataJSON().settings
          saved.push(naming)
        }
        return jsonResponse(naming)(route)
      }),
      { name: 'backoffice-shell', match: () => true, handler: jsonResponse({ items: [] }) },
    ],
  })
  await page.goto('/media-manager')
}

test.beforeEach(({ isMobile }) => test.skip(isMobile, 'The media manager is for a large screen.'))

test('what the browser had kept is shared, then changed for everyone', async ({ page }) => {
  const saved = []
  await openPage(page, saved)
  await expect.poll(() => saved.length).toBe(1)
  expect(saved[0].rules).toEqual([{ find: 'x265', replace: '', is_expression: false, is_on: true }])

  await page.locator('.mm-btn-config').click()
  const window = page.getByRole('dialog', { name: 'Configuration' })
  await expect(window.getByLabel('Apply this replacement')).toBeChecked()
  await window.getByLabel('Films').fill('{title} [{year}] ')
  await window.getByRole('button', { name: 'quality', exact: true }).last().click()
  // Nothing is cut on the right, in a window narrower than that of the new version.
  const edge = async target => {
    const { x, width } = await target.boundingBox()
    return x + width
  }
  const remove = window.getByRole('button', { name: 'Remove this replacement' })
  expect(await edge(remove)).toBeLessThan(await edge(window))
  await expect(window.getByText('My film [2019] 1080p')).toBeVisible()
  await window.getByRole('button', { name: 'Save for everyone' }).click()

  await expect.poll(() => saved.at(-1).movie).toBe('{title} [{year}] {quality}')
  await page.reload()
  await expect(page.locator('.mm-btn-config')).toBeVisible()
  // Given once: nothing is left of it in the browser.
  expect(await page.evaluate(() => window.localStorage.getItem('mk_custom_rules'))).toBeNull()
  expect(saved).toHaveLength(2)
})

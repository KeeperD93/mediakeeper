// Renaming a series from its folder: real double clicks, which tick a folder before opening it.
// Fictional titles, every API call mocked.

import { test, expect } from '@playwright/test'
import { jsonResponse, mockApi } from './_fixtures/api-mocks.js'
import { ADMIN_SIGN_IN_ANSWER } from './_fixtures/portal-auth-mocks.js'
import { usualNames } from '../src/views/__tests__/usualNames.js'

const ROOT = '/media/series'
const SHOW = 'Test Show (2005)'
const SERIES = [
  { id: 1, title: 'Test Show', year: '1963', type: 'tv' },
  { id: 2, title: 'Test Show', year: '2005', type: 'tv' },
]
const row = type => path => ({ name: path.split('/').at(-1), path, type, size: 1024 ** 3 })
const folders = (...paths) => paths.map(row('folder'))
// As a server that sorts letter by letter would give them.
const episodes = season =>
  [1, 10, 11, 2, 3].map(n =>
    row('file')(`${ROOT}/${SHOW}/Saison ${season}/Épisode ${n} Test ${n}.mkv`),
  )
const LISTS = {
  '': folders(`${ROOT}/${SHOW}`),
  [SHOW]: folders(...['01', '10', '02'].map(n => `${ROOT}/${SHOW}/Saison ${n}`)),
  ...Object.fromEntries(['01', '02', '10'].map(n => [`${SHOW}/Saison ${n}`, episodes(n)])),
}

async function openPage(page) {
  await page.addInitScript(() => window.localStorage.setItem('mediakeeper_locale', 'en'))
  const answer = (pathname, body) => ({
    name: pathname,
    match: url => decodeURIComponent(url.pathname) === pathname,
    handler: route =>
      jsonResponse(typeof body === 'function' ? body(new URL(route.request().url())) : body)(route),
  })
  const names = [1, 2, 3, 10, 11].map(number => ({ number, name: `Test ${number}` }))
  await mockApi(page, {
    overrides: [
      answer('/api/auth/me', ADMIN_SIGN_IN_ANSWER),
      answer('/api/portal/auth/me', ADMIN_SIGN_IN_ANSWER),
      answer('/api/media/categories', [{ key: 'series', label: 'Series', path: ROOT }]),
      answer('/api/media/rootpath/series', { path: ROOT }),
      answer('/api/media/files/series', url => ({
        items: LISTS[url.searchParams.get('subpath') ?? ''],
        hidden: 0,
      })),
      answer('/api/media/tags', {}),
      {
        name: 'naming/write',
        match: url => url.pathname === '/api/media/naming/write',
        handler: route => jsonResponse(usualNames(route.request().postDataJSON()))(route),
      },
      answer('/api/media/tmdb/search/tv', url =>
        SERIES.filter(s => [null, s.year].includes(url.searchParams.get('year'))),
      ),
      answer(
        '/api/media/tmdb/tv/2/seasons',
        [1, 2, 10].map(number => ({ number, episodes: 5 })),
      ),
      ...[1, 2, 10].map(n => answer(`/api/media/tmdb/tv/2/season/${n}`, names)),
      { name: 'backoffice-shell', match: () => true, handler: jsonResponse({ items: [] }) },
    ],
  })
  await page.goto('/media-manager')
  // The kind of title: a tab and the window to move files have a button of this name too.
  await page.locator('.mm-type-btn', { hasText: 'Series' }).click()
}

const listed = page => page.locator('.mm-file-row .mm-fname').allTextContents()
const season = page => page.locator('.mm-season-sel')

test.beforeEach(({ isMobile }) => test.skip(isMobile, 'The media manager is for a large screen.'))

test('a series stays chosen from its folder to its seasons', async ({ page }) => {
  await openPage(page)
  await page.locator('.mm-file-row', { hasText: SHOW }).dblclick()
  await expect(page.locator('.mm-tmdb-card.selected')).toContainText('2005')
  expect((await listed(page)).map(name => name.trim())).toEqual([
    'Saison 01',
    'Saison 02',
    'Saison 10',
  ])

  await page.locator('.mm-file-row', { hasText: 'Saison 02' }).dblclick()

  await expect(page.locator('.mm-file-row')).toHaveCount(5)
  await expect(page.locator('.mm-tmdb-card.selected')).toContainText('2005')
  await expect(season(page)).toHaveValue('2')
})

test('names of several seasons at once go to the files of their numbers', async ({ page }) => {
  await openPage(page)
  await page.locator('.mm-file-row', { hasText: SHOW }).click()
  await expect(page.locator('.mm-tmdb-card.selected')).toContainText('2005')
  await page.getByRole('button', { name: 'Checked files' }).click()
  await expect(page.locator('.mm-new-row')).toHaveCount(15)
  await page.getByRole('button', { name: 'Clear' }).click()

  await season(page).selectOption({ label: 'All seasons' })
  await page.getByRole('button', { name: 'Add season' }).click()
  await expect(page.locator('.mm-new-row')).toHaveCount(15)

  await expect(page.locator('.mm-new-row.warn, .mm-new-row.warn-strong')).toHaveCount(0)
})

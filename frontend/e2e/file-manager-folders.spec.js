// Going through the folders of the new media manager, by mouse and by keyboard. Fictional titles.
import { test, expect } from '@playwright/test'
import { mockFileManager, SHOW } from './_fixtures/file-manager.js'

const lines = page => page.locator('.fm-line')
// Where a click ticks: the middle of a line holds its new name.
const cells = page => page.locator('.fm-line .fm-name')
const names = page => page.locator('.fm-line .fm-open, .fm-line .fm-file').allTextContents()
const here = page => page.locator('.fm-here')
const trimmed = list => list.map(one => one.trim())

test.beforeEach(({ isMobile }) => test.skip(isMobile, 'The media manager is for a large screen.'))

test('from a season to the next without climbing back, and back with the browser', async ({
  page,
}) => {
  await mockFileManager(page)
  await page.goto('/media-manager?place=series')
  await page.getByRole('button', { name: SHOW, exact: true }).click()
  await page.getByRole('button', { name: 'Season 01', exact: true }).click()
  await expect(here(page)).toHaveText('Season 01')
  await expect(lines(page)).toHaveCount(6)

  await page.locator('.fm-around').getByRole('button', { name: 'Season 02' }).last().click()
  await expect(here(page)).toHaveText('Season 02')
  await page.keyboard.press('Alt+ArrowRight')
  await expect(here(page)).toHaveText('Season 03')
  // The last one: nothing after it.
  await expect(page.getByRole('button', { name: 'Last', exact: true })).toBeDisabled()
  await page.keyboard.press('Alt+ArrowRight')
  await expect(here(page)).toHaveText('Season 03')

  await page.goBack()
  await expect(here(page)).toHaveText('Season 02')
  await page.reload()
  await expect(here(page)).toHaveText('Season 02')
  await page.keyboard.press('Backspace')
  await expect(here(page)).toHaveText(SHOW)
})

test('lines are ticked as everywhere else, and the keyboard is enough', async ({ page }) => {
  await mockFileManager(page)
  await page.goto(`/media-manager?place=series&path=${encodeURIComponent(`${SHOW}/Season 01`)}`)
  const ticked = page.locator('.fm-line.on')
  await cells(page).nth(1).click()
  await expect(ticked).toHaveCount(1)
  await cells(page)
    .nth(4)
    .click({ modifiers: ['Shift'] })
  await expect(ticked).toHaveCount(4)
  await cells(page)
    .nth(2)
    .click({ modifiers: ['Control'] })
  await expect(ticked).toHaveCount(3)
  await cells(page).nth(0).click()
  await expect(ticked).toHaveCount(1)
  await page.keyboard.press('Escape')
  await expect(ticked).toHaveCount(0)

  await page.keyboard.press('End')
  await page.keyboard.press('Space')
  await page.keyboard.press('Shift+ArrowUp')
  await expect(ticked).toHaveCount(2)
  await page.keyboard.press('Control+a')
  await expect(page.locator('.fm-ticked')).toHaveText('6 ticked')
})

test('the list is filtered and sorted, and says what it leaves out', async ({ page }) => {
  await mockFileManager(page)
  await page.goto('/media-manager')
  await expect(lines(page)).toHaveCount(3)
  await expect(page.locator('.fm-tag--new')).toHaveCount(1)
  await page.getByRole('button', { name: 'Size' }).click()
  expect(trimmed(await names(page))).toEqual([
    'Test.Show.S03.1080p',
    'Test.Movie.2019.1080p.mkv',
    'Another.Movie.1984.720p.avi',
  ])
  await page.getByRole('button', { name: 'Size' }).click()
  expect(trimmed(await names(page)).at(-1)).toBe('Test.Movie.2019.1080p.mkv')

  await page.getByRole('button', { name: '1 item not shown' }).click()
  await expect(page.locator('.fm-other')).toContainText('readme.txt')
  await page.keyboard.press('Control+f')
  await page.keyboard.type('another')
  await expect(lines(page)).toHaveCount(1)
})

test('thousands of files are drawn as the list is read', async ({ page }) => {
  await mockFileManager(page)
  await page.goto('/media-manager?place=films')
  await expect(page.locator('.fm-counts')).toHaveText('400 files')
  expect(await lines(page).count()).toBeLessThan(400)
  await cells(page).first().click()
  await page.keyboard.press('End')
  await expect(lines(page)).toHaveCount(400)
  await expect(lines(page).last()).toBeFocused()
})

test('every place at once, one of them out of reach', async ({ page }) => {
  await mockFileManager(page, {
    answers: { '/api/media/folder/series': { error: 'permission_denied' } },
  })
  await page.goto('/media-manager')
  await page.getByRole('button', { name: 'Show all' }).click()
  await expect(page.getByRole('alert')).toContainText('Series')
  await expect(page.locator('.fm-tag', { hasText: 'Downloads' })).toHaveCount(3)
})

test('the places are put in order, added and taken out of the list', async ({ page }) => {
  const sent = await mockFileManager(page)
  await page.goto('/media-manager')
  const tabs = page.locator('.fm-tab')
  // Until the places are there, the first one is the button that adds them.
  await expect(tabs.first()).toHaveText('Downloads')
  await tabs.first().focus()
  await page.keyboard.press('Alt+ArrowRight')
  await expect(tabs.first()).toHaveText('Series')
  await expect(tabs.nth(1)).toBeFocused()
  await expect
    .poll(() => sent)
    .toContainEqual([
      'PUT',
      '/api/media/categories/order',
      { keys: ['series', 'downloads', 'films'] },
    ])

  await tabs.first().click({ button: 'right' })
  await page.getByRole('menuitem', { name: 'Remove from the list' }).click()
  await page.getByRole('button', { name: 'Cancel' }).click()
  expect(sent.filter(([method]) => method === 'DELETE')).toEqual([])

  await page.getByRole('button', { name: 'Place', exact: true }).click()
  await page.getByRole('button', { name: 'media', exact: true }).click()
  await page.getByRole('button', { name: 'photos' }).click()
  await expect(page.getByLabel('Displayed name')).toHaveValue('photos')
  await page.getByRole('button', { name: 'Add', exact: true }).click()
  await expect
    .poll(() => sent)
    .toContainEqual(['POST', '/api/media/categories', { label: 'photos', path: '/media/photos' }])
})

test('from one version to the other, and the account keeps the choice', async ({ page }) => {
  const sent = await mockFileManager(page, { version: 'classic' })
  await page.goto('/media-manager')
  await page.getByRole('button', { name: 'Try the new version' }).click()
  await expect(page.locator('.fm-list')).toBeVisible()
  expect(sent).toContainEqual(['POST', '/api/auth/preferences', { file_manager: 'new' }])
  await page.getByRole('button', { name: 'Back to the previous version' }).click()
  await expect(page.locator('.cinema-mm')).toBeVisible()
})

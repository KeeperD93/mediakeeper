// The new names of the new media manager, in a real browser: dragging, writing, choosing. Fictional titles.
import { test, expect } from '@playwright/test'
import { file, mockFileManager, SHOW } from './_fixtures/file-manager.js'

const PATH = `${SHOW}/Season 02`
const NAMES = ['show.s02e01.mkv', 'show.s02e02.mkv', 'bonus.mkv', 'show.s02e04.mkv']
const lines = page => page.locator('.fm-line')
const fields = page => page.locator('.fm-new-input')
const values = page => fields(page).evaluateAll(all => all.map(one => one.value))

test.beforeEach(async ({ page, isMobile }) => {
  test.skip(isMobile, 'The media manager is for a large screen.')
  await mockFileManager(page, {
    answers: {
      '/api/media/folder/series': {
        items: NAMES.map(name => file(`/media/series/${PATH}/${name}`)),
        others: [],
        unnamed: 0,
        unreadable: 0,
        siblings: [],
      },
    },
  })
  await page.goto(`/media-manager?place=series&path=${encodeURIComponent(PATH)}`)
  await expect(fields(page).first()).toHaveValue('Test Show - S02E01 - Part 1')
})

test('a name is dragged to another file', async ({ page }) => {
  const grip = page.locator('.fm-grip').nth(3)
  await grip.dragTo(lines(page).nth(2))
  expect(await values(page)).toEqual([
    'Test Show - S02E01 - Part 1',
    'Test Show - S02E02 - Part 2',
    'Test Show - S02E04 - Part 4',
    'Test Show - S01E03 - Part 3',
  ])
  await expect(page.locator('.fm-state').nth(2)).toHaveText('Name moved')
})

test('names are written one after the other with the keyboard alone', async ({ page }) => {
  await page.locator('.fm-line .fm-name').first().click()
  await page.keyboard.press('ArrowDown')
  await page.keyboard.press('F2')
  await page.keyboard.type('Mine')
  await page.keyboard.press('Enter')
  await page.keyboard.type('Yours')
  await page.keyboard.press('Escape')
  expect((await values(page)).slice(1, 3)).toEqual(['Mine', 'Test Show - S01E03 - Part 3'])
  await page.keyboard.press('F2')
  await page.keyboard.press('ArrowUp')
  await expect(fields(page).nth(1)).toBeFocused()
  await page.keyboard.press('ArrowDown')
  await page.keyboard.press('Escape')
  // Back on the line: the keys are those of the list again.
  await expect(lines(page).nth(2)).toBeFocused()
})

test('a model of names is changed with the words of the page', async ({ page }) => {
  await page.locator('.fm-model').click()
  const series = page.getByRole('textbox', { name: 'Series' })
  await series.fill('x')
  await series.press('Home')
  await page.getByRole('button', { name: 'episode', exact: true }).click()
  await expect(series).toHaveValue('{episode}x')
  await page.getByRole('button', { name: 'Save for everyone' }).click()
  await expect(fields(page).nth(1)).toHaveValue('02x')
})

test('the missing episodes are told, and the differences shown', async ({ page }) => {
  await expect(page.locator('.fm-missing')).toContainText('episodes 5, 6, 7 are missing')
  await page.getByRole('button', { name: 'Name settings' }).click()
  await page.getByLabel('Show the differences').check()
  await expect(page.locator('.fm-parts').first().locator('ins').first()).toContainText('Test Show')
})

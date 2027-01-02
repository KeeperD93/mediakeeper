// What is done to the files in the new media manager, in a real browser. Fictional titles.
import { test, expect } from '@playwright/test'
import { file, mockFileManager, SHOW } from './_fixtures/file-manager.js'

const PATH = `${SHOW}/Season 02`
const FOLDER = `/media/series/${PATH}`
const NAMES = ['show.s02e01.mkv', 'show.s02e02.mkv']
const actions = page => page.locator('.fm-actions')
const gestures = sent =>
  sent.filter(([, path]) => path === '/api/media/gestures').map(([, , body]) => body)

async function open(page, options = {}) {
  const sent = await mockFileManager(page, options)
  await page.goto(`/media-manager?place=series&path=${encodeURIComponent(PATH)}`)
  await expect(page.locator('.fm-new-input').first()).toHaveValue('Test Show - S02E01 - Part 1')
  return sent
}

test.beforeEach(({ isMobile }) => {
  test.skip(isMobile, 'The media manager is for a large screen.')
})

test('the ticked files are renamed, and the gesture is taken back with the keyboard', async ({
  page,
}) => {
  const sent = await open(page)
  await page.getByRole('button', { name: 'Rename here (6)' }).click()
  await expect(actions(page)).toContainText('6 files renamed.')
  await page.keyboard.press('Control+z')
  // Not the button of the bar, that the question covers.
  await page.getByRole('dialog').getByRole('button', { name: 'Undo this action' }).click()
  await expect(actions(page)).toContainText('1 item put back.')
  expect(gestures(sent)[0].lines[0]).toMatchObject({
    path: `${FOLDER}/show.s02e01.mkv`,
    name: 'Test Show - S02E01 - Part 1.mkv',
  })
  expect(sent.filter(([, path]) => path.endsWith('/undo'))).toHaveLength(1)
})

test('what can be done stays in sight at the end of a long list', async ({ page }) => {
  await mockFileManager(page, {
    answers: {
      '/api/media/naming/propose': { files: [], titles: [], is_silent: false, is_partial: false },
    },
  })
  await page.goto('/media-manager?place=films')
  await page.locator('.fm-line').first().click()
  await page.keyboard.press('End')
  await expect(actions(page).getByRole('button', { name: 'Move…' })).toBeInViewport()
  const [list, bar] = [
    await page.locator('.fm-line').last().boundingBox(),
    await actions(page).boundingBox(),
  ]
  expect(bar.y + bar.height).toBeLessThanOrEqual(page.viewportSize().height)
  expect(list).not.toBeNull()
})

test('a folder is chosen and made with the keyboard alone', async ({ page }) => {
  const sent = await open(page)
  await page.getByRole('button', { name: 'Move…' }).focus()
  await page.keyboard.press('Enter')
  const dialog = page.getByRole('dialog', { name: 'In which folder?' })
  await expect(dialog.getByRole('button', { name: SHOW })).toBeVisible()
  // Escape closes it, and the keys are those of the page again.
  await page.keyboard.press('Escape')
  await expect(dialog).toBeHidden()
  await expect(page.getByRole('button', { name: 'Move…' })).toBeFocused()
  await page.keyboard.press('Enter')
  await dialog.getByRole('button', { name: SHOW }).focus()
  await page.keyboard.press('Enter')
  await dialog.getByRole('textbox', { name: 'Make a folder here' }).fill('Season 04')
  await page.keyboard.press('Enter')
  await expect(actions(page)).toContainText('6 items moved.')
  expect(gestures(sent)[0].lines[0].folder).toBe(`/media/series/${SHOW}/Season 04`)
})

test('each file goes where its title is, under its new name', async ({ page }) => {
  const sent = await open(page)
  await page.getByRole('button', { name: 'Rename and put away…' }).click()
  const dialog = page.getByRole('dialog', { name: 'Put each file where it belongs' })
  await expect(dialog).toContainText(`Series › ${SHOW} › Season 02`)
  await dialog.getByRole('button', { name: 'Put away 6 files' }).click()
  await expect(actions(page)).toContainText('6 items moved.')
  expect(gestures(sent)[0].lines[5]).toMatchObject({
    folder: FOLDER,
    name: 'Test Show - S02E06 - Part 6.mkv',
  })
})

test('a file already there is kept unless somebody says otherwise', async ({ page }) => {
  const taken = line => ({
    result: 'destination_exists',
    blocker: line.path,
    existing: { size: 1000, mtime: 1 },
  })
  const sent = await open(page, {
    answers: {
      '/api/media/folder/series': {
        items: NAMES.map(name => file(`${FOLDER}/${name}`)),
        others: [],
        unnamed: 0,
        unreadable: 0,
        siblings: [],
        here: FOLDER,
      },
    },
    outcome: ({ lines }) =>
      lines.some(one => one.replaces)
        ? {}
        : { status: 'partial', done: 0, undoable: 0, line: taken },
  })
  await page.getByRole('button', { name: 'Move…' }).click()
  await page.getByRole('button', { name: 'Put it here' }).click()
  const dialog = page.getByRole('dialog', { name: '2 files are already there' })
  await expect(dialog.getByRole('radio', { name: 'Keep the old one', checked: true })).toHaveCount(
    2,
  )
  await dialog.getByRole('radio', { name: 'Replace' }).first().click()
  await dialog.getByRole('button', { name: 'Replace 1 file' }).click()
  await expect(dialog).toBeHidden()
  expect(gestures(sent)[1].lines).toHaveLength(1)
  expect(gestures(sent)[1].lines[0].replaces).toEqual({ size: 1000, mtime: 1 })
})

test('deleting says what goes to the trash, and can be taken back', async ({ page }) => {
  const sent = await open(page)
  await page.locator('.fm-line .fm-name').nth(2).click({ button: 'right' })
  await page.getByRole('menuitem', { name: 'Delete' }).click()
  const dialog = page.locator('.mk-confirm-overlay')
  await expect(dialog).toContainText('Move 6 items to the trash?')
  await expect(dialog).toContainText('With 1 subtitle or picture')
  expect(gestures(sent)).toEqual([])
  await dialog.getByRole('button', { name: 'Move to the trash' }).click()
  await expect(actions(page)).toContainText('6 items moved to the trash.')
  await actions(page).getByRole('button', { name: 'Undo this action' }).click()
  await expect(dialog).toContainText('come back from the trash')
  await page.keyboard.press('Escape')
  await page.getByRole('button', { name: 'Last actions' }).click()
  await expect(page.getByRole('link', { name: 'See the trash' })).toHaveAttribute(
    'href',
    '/duplicates?tab=trash',
  )
})

test('the folders a move emptied are offered to be deleted, with what they still hold', async ({
  page,
}) => {
  const folder = '/media/downloads/Test.Show.S02.1080p-TEAM'
  const sent = await open(page, {
    emptied: ({ kind }) => (kind === 'move' ? [{ path: folder, left: ['release.nfo'] }] : []),
  })
  await page.getByRole('button', { name: 'Rename and put away…' }).click()
  await page.getByRole('dialog').getByRole('button', { name: 'Put away 6 files' }).click()
  await page.getByRole('button', { name: 'Delete the emptied folder…' }).click()
  const dialog = page.getByRole('dialog', { name: 'Delete this emptied folder?' })
  await expect(dialog).toContainText('Test.Show.S02.1080p-TEAM · release.nfo')
  await dialog.getByRole('checkbox', { name: 'Delete right away' }).check()
  await expect(dialog).toContainText('for good: 1 file')
  await dialog.getByRole('button', { name: 'Delete' }).click()
  await expect(actions(page)).not.toContainText('emptied')
  expect(gestures(sent).at(-1)).toMatchObject({
    kind: 'delete',
    lines: [{ path: folder }],
    expected_files: 1,
  })
})

test('an episode already in its place under another name stays here, unless told otherwise', async ({
  page,
}) => {
  const there = [{ name: 'Test.Show.S02E01.720p.avi', size: 700 * 1024 ** 2, mtime: 1 }]
  const sent = await open(page, {
    answers: {
      '/api/media/already': request =>
        request.postDataJSON().files.map(({ first }) => (first === 1 ? there : [])),
    },
  })
  await page.getByRole('button', { name: 'Rename and put away…' }).click()
  const dialog = page.getByRole('dialog')
  await expect(dialog).toContainText('You already have 1 of these files, under another name')
  await expect(dialog).toContainText('Already there: Test.Show.S02E01.720p.avi (700 MB)')
  await expect(dialog.getByRole('button', { name: 'Put away 5 files' })).toBeVisible()
  await dialog.getByText('Put it away too, and keep both').click()
  await dialog.getByRole('button', { name: 'Put away 6 files' }).click()
  await expect(dialog).toBeHidden()
  expect(gestures(sent)[0].lines).toHaveLength(6)
})

/**
 * The page left, then opened again: nothing of the first visit acts from
 * elsewhere, nor on what the second one shows.
 */
import { describe, it, expect, beforeEach, afterEach } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import fr from '@/locales/fr.json'
import * as state from '@/composables/mediaManagerState'
import { setCat, toggleMultiCat } from '@/composables/mediaManagerNavigation'
import { openFolderModal } from '@/composables/mediaManagerFolderModal'
import { openRenameFolderModal } from '@/composables/mediaManagerRenameFolder'
import {
  click,
  enter,
  file,
  fire,
  folder,
  hold,
  listed,
  messages,
  mountMediaManager,
  row,
  tick,
} from './mediaManagerPage'

const TABS = [
  { key: 'dl', label: 'Downloads', path: '/media/dl' },
  { key: 'series', label: 'Series', path: '/media/series' },
]

let answers
let page

beforeEach(() => {
  answers = {
    'files/dl': [file('A.mkv', '/media/dl'), file('B.mkv', '/media/dl')],
    'files/series': [folder('Test Show', '/media/series')],
    'files/series?subpath=Test Show': [file('S01E01.mkv', '/media/series/Test Show')],
  }
})
afterEach(() => page.unmount())

describe('MediaManagerView — left before its tabs were known', () => {
  let release

  beforeEach(async () => {
    release = hold(answers, 'categories', TABS)
    page = await mountMediaManager(answers)
    page.leave()
  })

  it('takes its shortcuts away', async () => {
    await release()
    await page.comeBack()
    await tick('A.mkv')
    page.leave()

    await page.press('Delete')

    expect(page.question()).toBeNull()
  })

  it('does not take the user back to the first tab once its answer comes', async () => {
    answers.categories = TABS
    await page.comeBack()
    setCat('series')
    await flushPromises()

    await release()

    expect(state.activeCat.value).toBe('series')
    expect(listed()).toEqual(['Test Show'])
  })
})

describe('MediaManagerView — left with a window about its folder', () => {
  beforeEach(async () => {
    page = await mountMediaManager(answers)
    setCat('series')
    await flushPromises()
    await enter('Test Show')
  })

  it.each([
    ['"Rename folder"', openRenameFolderModal, '.mr-overlay.show'],
    ['"Organize folders"', openFolderModal, '.mf-overlay.show'],
  ])('%s is closed when the page opens again, elsewhere', async (_name, open, shown) => {
    open()
    await flushPromises()
    expect(document.querySelector(shown)).not.toBeNull()

    page.leave()
    await page.comeBack()

    expect(document.querySelector(shown)).toBeNull()
  })

  it('"Rename folder" keeps the folder it was opened on', async () => {
    openRenameFolderModal()
    state.renameFolderValue.value = 'New Show'
    setCat('dl')
    await flushPromises()
    expect(document.querySelector('.mr-current-name').title).toBe('Test Show')

    await click('.mr-btn-primary')

    expect(page.asked).toEqual([
      ['rename-folder', { cat: 'series', subpath: 'Test Show', new_name: 'New Show' }],
    ])
    expect(state.subPath.value).toBe('')
  })

  it('"Organize folders" keeps the folder it was opened on', async () => {
    answers['rename-folder'] = { success: true, new_path: '/media/series/New Show' }
    openFolderModal()
    state.folderSeriesName.value = 'New Show'
    setCat('dl')
    await flushPromises()

    await click('.mf-btn-primary')

    expect(page.asked).toEqual([
      ['rename-folder', { cat: 'series', subpath: 'Test Show', new_name: 'New Show' }],
    ])
  })
})

describe('MediaManagerView — a name the server writes otherwise', () => {
  beforeEach(async () => {
    answers['files/series?subpath=Show - Reborn'] = [file('S01E01.mkv', '/media/series/x')]
    answers['rename-folder'] = { success: true, new_path: '/media/series/Show - Reborn' }
    answers.rename = answers['rename-folder']
    page = await mountMediaManager(answers)
    setCat('series')
    await flushPromises()
  })

  it.each([
    [
      '"Rename folder"',
      async () => {
        openRenameFolderModal()
        state.renameFolderValue.value = 'Show: Reborn?'
        await flushPromises()
        await click('.mr-btn-primary')
      },
    ],
    [
      '"Organize folders"',
      async () => {
        openFolderModal()
        state.folderSeriesName.value = 'Show: Reborn?'
        await flushPromises()
        await click('.mf-btn-primary')
      },
    ],
  ])('is the one %s opens', async (_name, rename) => {
    await enter('Test Show')

    await rename()

    expect(state.subPath.value).toBe('Show - Reborn')
    expect(listed()).toEqual(['S01E01.mkv'])
  })

  it('is the one the right-click menu announces', async () => {
    await fire(row('Test Show'), 'contextmenu')
    await click('.mm-ctx-item')
    const input = document.querySelector('.mm-inline-rename-body input')
    input.value = 'Show: Reborn?'
    input.dispatchEvent(new Event('input'))
    await flushPromises()

    await click('.mm-ctx-rename-modal .mm-btn-accent')

    expect(messages()).toEqual([fr.mediaManager.renamed.replace('{name}', 'Show - Reborn')])
  })
})

describe('MediaManagerView — opened again', () => {
  beforeEach(async () => {
    page = await mountMediaManager(answers)
  })

  it('shows the first tab at its root, not the folder left open elsewhere', async () => {
    setCat('series')
    await flushPromises()
    await enter('Test Show')
    page.leave()

    await page.comeBack()

    expect(state.activeCat.value).toBe('dl')
    expect(state.subPath.value).toBe('')
    expect(row('A.mkv')).toBeDefined()
  })

  it('shows the first tab alone, though every tab was shown when it was left', async () => {
    toggleMultiCat()
    await flushPromises()
    page.leave()

    await page.comeBack()

    expect(state.multiCatMode.value).toBe(false)
    expect(listed()).toEqual(['A.mkv', 'B.mkv'])
  })
})

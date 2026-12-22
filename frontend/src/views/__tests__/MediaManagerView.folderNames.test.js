/**
 * Renaming folders never mixes two of them unseen: no name that loses its
 * series, no name that another folder has, and a merge is told.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import fr from '@/locales/fr.json'
import * as state from '@/composables/mediaManagerState'
import { useToast } from '@/composables/useToast'
import { setCat, toggleMultiCat } from '@/composables/mediaManagerNavigation'
import { openFolderModal } from '@/composables/mediaManagerFolderModal'
import { folder, mountMediaManager } from './mediaManagerPage'

const TEXTS = fr.mediaManager
const MERGED = TEXTS.folderMerged.replace('{name}', 'Saison 01')

let answers
let page

beforeEach(async () => {
  vi.spyOn(console, 'error').mockImplementation(() => {})
  answers = {
    'files/dl': [folder('Show.A.S01', '/media/dl'), folder('Show.B.S01', '/media/dl')],
    'files/series': [folder('Test Show', '/media/series')],
    rename: ({ old_path, new_name }) => ({
      success: true,
      new_path: old_path.replace(/[^/]+$/, new_name),
    }),
  }
  page = await mountMediaManager(answers)
})
afterEach(() => {
  state.modalFolders.value.show = false
  page.unmount()
  vi.restoreAllMocks()
})

const messages = () => useToast().toasts.value.map(toast => toast.message)
const inputs = () => [...document.querySelectorAll('.mf-folder-input')]
const proposed = () => inputs().map(input => input.value)
const flagged = () =>
  inputs().flatMap((input, i) => (input.getAttribute('aria-invalid') === 'true' ? [i] : []))
const renameAll = () => document.querySelector('.mf-btn-accent')
const renamed = () => page.asked.map(([route, body]) => [route, body.old_path, body.new_name])

async function click(element) {
  element.click()
  await flushPromises()
}
async function type(i, value) {
  inputs()[i].value = value
  inputs()[i].dispatchEvent(new Event('input'))
  await flushPromises()
}
// Opens "Test Show", which holds these folders, then "Organize folders".
async function organize(...names) {
  answers['files/series?subpath=Test Show'] = names.map(n => folder(n, '/media/series/Test Show'))
  setCat('series')
  await flushPromises()
  document
    .querySelector('.mm-file-row')
    .dispatchEvent(new MouseEvent('click', { bubbles: true, detail: 2 }))
  await flushPromises()
  openFolderModal()
  await flushPromises()
}

describe('MediaManagerView — "Organize folders"', () => {
  it.each([
    ['a tab', () => {}],
    ['"All"', toggleMultiCat],
  ])('keeps the names at the root of %s, where each folder is another series', async (_n, go) => {
    go()
    state.selectedTmdb.value = null
    await flushPromises()
    state.selectedTmdb.value = { id: 1, title: 'Show A', year: '2020', type: 'tv' }

    openFolderModal()
    await flushPromises()

    expect(proposed()).toEqual(state.files.value.map(f => f.name))
    expect(renameAll().disabled).toBe(true)
  })

  it('renames, from "All", the folder of its own tab', async () => {
    answers['files/dl'] = [folder('Test Show', '/media/dl')]
    toggleMultiCat()
    await flushPromises()
    state.selectedTmdb.value = { id: 1, title: 'Show A', year: '2020', type: 'tv' }
    openFolderModal()
    await flushPromises()
    const i = state.folderExistingDirs.value.findIndex(d => d.path === '/media/series/Test Show')

    await type(i, 'New Show')
    await click(renameAll())

    expect(renamed()).toEqual([['rename', '/media/series/Test Show', 'New Show']])
  })

  it('proposes the seasons inside a series, and renames each folder by its path', async () => {
    await organize('Show S01', 'Show S02')
    expect(proposed()).toEqual(['Saison 01', 'Saison 02'])

    await click(renameAll())

    expect(renamed()).toEqual([
      ['rename', '/media/series/Test Show/Show S01', 'Saison 01'],
      ['rename', '/media/series/Test Show/Show S02', 'Saison 02'],
    ])
  })

  it('sends nothing while two folders would have the same name', async () => {
    await organize('Show S01 VF', 'Show S01 VO', 'Show S02')

    expect(flagged()).toEqual([0, 1])
    expect(document.querySelector('.mf-clash').textContent.trim()).toBe(TEXTS.folderNamesClash)
    expect(renameAll().disabled).toBe(true)

    await type(1, 'Saison 01 VO')

    expect(flagged()).toEqual([])
    expect(renameAll().disabled).toBe(false)
  })

  it.each([
    ['that another folder keeps', ['Saison 01', 'Show S02'], 1, 'Saison 01', [1]],
    ['told apart by a capital only', ['Saison 01', 'Show S02'], 1, 'saison 01', [1]],
    ['the server would clean up', ['Saison 01', 'Show S02'], 1, ' Saison  01, ', [1]],
    ['that another folder is about to leave', ['Saison 01', 'Saison 02'], 0, 'Saison 02', [0]],
  ])('refuses a name %s', async (_name, names, i, value, expected) => {
    await organize(...names)

    await type(i, value)

    expect(flagged()).toEqual(expected)
    expect(renameAll().disabled).toBe(true)
  })

  it('lets a folder change its own capitals', async () => {
    await organize('saison 01', 'Saison 02')

    expect(proposed()).toEqual(['Saison 01', 'Saison 02'])
    expect(flagged()).toEqual([])
  })

  it('tries again on the same folder after a refusal, and says why', async () => {
    const accept = answers.rename
    answers.rename = { error: 'destination_exists' }
    await organize('Show S01')
    await click(renameAll())
    expect(messages()).toContain(TEXTS.errors.destination_exists)

    answers.rename = accept
    await type(0, 'Saison 1 bis')
    await click(renameAll())

    expect(renamed().at(-1)).toEqual(['rename', '/media/series/Test Show/Show S01', 'Saison 1 bis'])
  })

  it('sends the names that were checked, not one edited meanwhile', async () => {
    const accept = answers.rename
    let release
    const released = new Promise(resolve => (release = resolve))
    answers.rename = async body => {
      await released
      return accept(body)
    }
    await organize('Show S01', 'Show S02')
    await click(renameAll())

    await type(1, 'Saison 01')
    release()
    await flushPromises()

    expect(renamed().map(([, , name]) => name)).toEqual(['Saison 01', 'Saison 02'])
  })

  it('tells that a folder joined one the list did not show yet', async () => {
    await organize('Show S01')
    answers.rename = {
      success: true,
      merged: true,
      new_path: '/media/series/Test Show/Saison 01',
    }

    await click(renameAll())

    expect(messages()).toContain(MERGED)
  })
})

describe('MediaManagerView — a folder that takes a name already there', () => {
  const merge = { success: true, merged: true, new_path: '/media/series/Test Show/Saison 01' }

  it('is told by the main button of "Organize folders"', async () => {
    await organize('Show S01')
    answers['rename-folder'] = { ...merge, new_path: '/media/series/Saison 01' }
    await click(document.querySelector('.mf-modal .mf-input-wrap input'))
    state.folderSeriesName.value = 'Saison 01'
    await flushPromises()

    await click(document.querySelector('.mf-btn-primary'))

    expect(page.asked).toEqual([
      ['rename-folder', { cat: 'series', subpath: 'Test Show', new_name: 'Saison 01' }],
    ])
    expect(messages()).toContain(MERGED)
    expect(state.subPath.value).toBe('Saison 01')
  })

  it('is told by the "Rename folder" window', async () => {
    await organize('Show S01')
    state.modalFolders.value.show = false
    answers['rename-folder'] = merge
    await click(document.querySelector('.mm-header-actions button'))
    state.renameFolderValue.value = 'Saison 01'
    await flushPromises()

    await click(document.querySelector('.mr-btn-primary'))

    expect(messages()).toEqual([MERGED])
  })

  it('is told by the right-click menu', async () => {
    answers.rename = merge
    document
      .querySelector('.mm-file-row')
      .dispatchEvent(new MouseEvent('contextmenu', { bubbles: true, cancelable: true }))
    await flushPromises()
    await click(document.querySelector('.mm-ctx-item'))
    const input = document.querySelector('.mm-inline-rename-body input')
    input.value = 'Saison 01'
    input.dispatchEvent(new Event('input'))
    await flushPromises()

    await click(document.querySelector('.mm-ctx-rename-modal .mm-btn-accent'))

    expect(messages()).toEqual([MERGED])
  })
})

it('creates the seasons in the series that was open, though another tab is by now', async () => {
  await organize('Show S01')
  state.folderSeriesName.value = 'New Show'
  state.folderSeasonTags.value = [{ season: 2, active: true }]
  let release
  const released = new Promise(resolve => (release = resolve))
  answers['rename-folder'] = async () => {
    await released
    return { success: true, new_path: '/media/series/New Show' }
  }
  await click(document.querySelector('.mf-btn-primary'))

  setCat('dl')
  release()
  await flushPromises()

  expect(page.asked.at(-1)).toEqual([
    'create-folders',
    { folders: [{ parent_path: '/media/series/New Show', folder_name: 'Saison 02' }] },
  ])
  expect(state.subPath.value).toBe('')
})

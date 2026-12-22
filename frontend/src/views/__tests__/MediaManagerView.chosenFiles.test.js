/**
 * A window, a menu or a long request acts on the files it was opened on: the
 * list may reload or show another tab meanwhile, never swap them for others.
 */
import { describe, it, expect, beforeEach, afterEach } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import fr from '@/locales/fr.json'
import * as state from '@/composables/mediaManagerState'
import {
  applyRenameInPlace,
  loadFiles,
  setCat,
  toggleMultiCat,
} from '@/composables/mediaManagerNavigation'
import { execRenameFolder, openRenameFolderModal } from '@/composables/mediaManagerRenameFolder'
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

const EPISODES = [1, 2, 3].map(n => file(`S01E0${n}.mkv`, '/media/dl'))
const GONE = fr.mediaManager.noLongerListed.replace('{name}', 'S01E02.mkv')

let answers
let page

beforeEach(async () => {
  answers = {
    'files/dl': EPISODES,
    'files/movies': [file('Test Movie.mkv', '/media/movies')],
    'files/series': [folder('Test Show', '/media/series')],
  }
  page = await mountMediaManager(answers)
})
afterEach(() => page.unmount())

// "Extract" or "Move", at the end of the toolbar while something is ticked.
const clickTickedAction = () =>
  click([...document.querySelectorAll('.mm-toolbar .mm-btn-accent')].at(-1))
// What a move ending behind an open window does to the list.
async function reloadWithout(...names) {
  answers['files/dl'] = EPISODES.filter(f => !names.includes(f.name))
  await loadFiles()
  await flushPromises()
}

describe('MediaManagerView — the list shown is that of the open tab', () => {
  it('ignores a list that answers after another tab was opened', async () => {
    const releaseMovies = hold(answers, 'files/movies', [file('Test Movie.mkv', '/media/movies')])

    await page.press('ArrowRight')
    await page.press('ArrowRight')
    await releaseMovies()

    expect(state.activeCat.value).toBe('series')
    expect(listed()).toEqual(['Test Show'])
  })

  it('ignores the list of every tab once one of them was opened', async () => {
    const releaseSeries = hold(answers, 'files/series', [folder('Test Show', '/media/series')])

    toggleMultiCat()
    setCat('movies')
    await releaseSeries()

    expect(listed()).toEqual(['Test Movie.mkv'])
  })

  it('leaves nothing of the previous tab to delete while the next one loads', async () => {
    hold(answers, 'files/movies', [])

    await page.press('ArrowRight')
    const tickAll = document.querySelector('.mm-chkbox')
    tickAll.checked = true
    tickAll.dispatchEvent(new Event('change'))
    await page.press('Delete')

    expect(page.question()).toBeNull()
  })

  it('leaves nothing ticked behind the list while it is read again', async () => {
    await tick('S01E01.mkv')
    hold(answers, 'files/dl', EPISODES)
    loadFiles()
    await flushPromises()

    await page.press('Delete')

    expect(state.checked.value.size).toBe(0)
    expect(page.question()).toBeNull()
  })

  it('reads every tab again when "All" is refreshed', async () => {
    toggleMultiCat()
    await loadFiles()
    await flushPromises()

    expect(listed()).toEqual(['Test Show', ...EPISODES.map(f => f.name), 'Test Movie.mkv'])
  })
})

describe('MediaManagerView — right-click menu', () => {
  beforeEach(() => fire(row('S01E02.mkv'), 'contextmenu'))

  it('deletes the file it was opened on', async () => {
    await reloadWithout('S01E01.mkv')

    await click('.mm-ctx-danger')
    await click('.mk-confirm-btn-confirm')

    expect(page.asked).toEqual([['delete-batch', { paths: ['/media/dl/S01E02.mkv'] }]])
  })

  it('opens the move window on that file', async () => {
    await reloadWithout('S01E01.mkv')

    await click(document.querySelectorAll('.mm-ctx-item')[1])

    expect(state.moveSources.value.map(f => f.name)).toEqual(['S01E02.mkv'])
  })

  it.each([0, 1, 2, 3])('refuses item %i once the file has left the list', async item => {
    await reloadWithout('S01E02.mkv')

    await click(document.querySelectorAll('.mm-ctx-item')[item])

    expect(messages()).toEqual([GONE])
    expect(page.question()).toBeNull()
    expect(state.modalMoveShow.value).toBe(false)
    expect(document.querySelector('.mm-ctx-rename-modal')).toBeNull()
    expect(page.asked).toEqual([])
  })
})

describe('MediaManagerView — right-click menu, its file renamed meanwhile', () => {
  it('still means that file, not the one that has its name by now', async () => {
    await fire(row('S01E02.mkv'), 'contextmenu')
    applyRenameInPlace('/media/dl/S01E02.mkv', '/media/dl/S01E00.mkv')
    applyRenameInPlace('/media/dl/S01E03.mkv', '/media/dl/S01E02.mkv')
    await flushPromises()

    await click('.mm-ctx-danger')

    expect(page.question().items).toEqual(['S01E00.mkv'])
  })

  it('refuses a name that only another renamed file has', async () => {
    await fire(row('S01E02.mkv'), 'contextmenu')
    state.filtered.value = [EPISODES[2]]
    applyRenameInPlace('/media/dl/S01E03.mkv', '/media/dl/S01E02.mkv')
    await flushPromises()

    await click('.mm-ctx-danger')

    expect(messages()).toEqual([GONE])
  })
})

describe('MediaManagerView — a range of files', () => {
  it('starts in the list on screen', async () => {
    answers['files/movies'] = [1, 2, 3].map(n => file(`Movie ${n}.mkv`, '/media/movies'))
    await fire(row('S01E03.mkv'), 'click', { detail: 1 })
    setCat('movies')
    await flushPromises()

    await fire(row('Movie 1.mkv'), 'click', { detail: 1, shiftKey: true })

    expect([...state.checked.value]).toEqual([0])
  })
})

describe('MediaManagerView — "Rename" window of the right-click menu', () => {
  beforeEach(async () => {
    await fire(row('S01E02.mkv'), 'contextmenu')
    await click('.mm-ctx-item')
    state.checked.value = new Set([0])
  })

  it('takes the focus, its name selected', () => {
    const input = document.querySelector('.mm-inline-rename-body input')
    expect(document.activeElement).toBe(input)
    expect(input.value.slice(input.selectionStart, input.selectionEnd)).toBe('S01E02.mkv')
  })

  it.each(['Delete', 'Backspace', 'ArrowRight'])('%s stays out of the page', async key => {
    document.activeElement.blur()

    await page.press(key)

    expect(page.question()).toBeNull()
    expect(state.activeCat.value).toBe('dl')
  })

  it('closes on Escape, the selection kept', async () => {
    await page.press('Escape')

    expect(document.querySelector('.mm-ctx-rename-modal')).toBeNull()
    expect(state.checked.value.size).toBe(1)
  })
})

describe('MediaManagerView — another tab opened meanwhile', () => {
  // The same folder name in both tabs, with a different episode in each.
  beforeEach(async () => {
    answers['files/dl'] = [folder('Pack', '/media/dl')]
    answers['files/dl?subpath=Pack'] = [
      folder('A Show', '/media/dl/Pack'),
      folder('Test Show', '/media/dl/Pack'),
    ]
    answers['files/dl?subpath=Pack/Test Show'] = [file('new.mkv', '/media/dl/Pack/Test Show')]
    answers['files/series?subpath=Test Show'] = [file('kept.mkv', '/media/series/Test Show')]
    await loadFiles()
    await flushPromises()
    await enter('Pack')
    state.checked.value = new Set([0, 1])
    await flushPromises()
  })

  it('extracts the files of the folders that were ticked', async () => {
    const release = hold(answers, 'files/dl?subpath=Pack/A Show', [])
    await clickTickedAction()

    setCat('series')
    await release()

    expect(page.asked).toEqual([
      ['move', { src_path: '/media/dl/Pack/Test Show/new.mkv', dest_folder: '/media/dl/Pack' }],
    ])
  })

  it('extracts once, though the button is pressed twice', async () => {
    const release = hold(answers, 'files/dl?subpath=Pack/A Show', [])
    await clickTickedAction()
    await clickTickedAction()

    await release()

    expect(page.asked).toHaveLength(1)
  })

  it('does not bring the files of the ticked folders into the other tab', async () => {
    state.searchType.value = 'movie'
    state.selectedTmdb.value = { id: 1, title: 'Test Movie', type: 'movie', year: '2020' }
    await flushPromises()
    const release = hold(answers, 'files/dl?subpath=Pack/A Show', [])
    await click('.mm-center-actions .mm-btn-full')

    setCat('series')
    await release()

    expect(listed()).toEqual(['Test Show'])
    expect(state.newNames.value).toEqual([])
  })

  it('names, from "All", the files of the folder that was ticked', async () => {
    toggleMultiCat()
    await flushPromises()
    state.searchType.value = 'movie'
    state.selectedTmdb.value = { id: 1, title: 'Test Movie', type: 'movie', year: '2020' }
    state.checked.value = new Set([listed().indexOf('Test Show')])
    await flushPromises()

    await click('.mm-center-actions .mm-btn-full')

    expect(state.newNames.value.map(n => n.path)).toEqual(['/media/series/Test Show/kept.mkv'])
  })

  it('a folder renamed does not rename the place opened since', async () => {
    const release = hold(answers, 'rename-folder', { success: true })
    openRenameFolderModal()
    state.renameFolderValue.value = 'New Pack'
    const renaming = execRenameFolder()

    setCat('series')
    await release()
    await renaming

    expect(page.asked).toEqual([
      ['rename-folder', { cat: 'dl', subpath: 'Pack', new_name: 'New Pack' }],
    ])
    expect(state.subPath.value).toBe('')
  })
})

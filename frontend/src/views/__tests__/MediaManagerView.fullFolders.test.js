/**
 * A folder is called empty only when it is: what the list leaves out is
 * counted, a folder that could not be read says so, and the question that
 * precedes a deletion tells what goes away with a folder.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import fr from '@/locales/fr.json'
import * as state from '@/composables/mediaManagerState'
import { useToast } from '@/composables/useToast'
import { loadFiles, setCat, toggleMultiCat } from '@/composables/mediaManagerNavigation'
import { file, folder, mountMediaManager } from './mediaManagerPage'

const TEXTS = fr.mediaManager
// The form of a text for one or several, its values filled in.
const text = (key, form, values) =>
  Object.entries(values).reduce(
    (sentence, [name, value]) => sentence.replace(`{${name}}`, value),
    TEXTS[key].split(' | ')[form],
  )

let answers
let page

beforeEach(async () => {
  vi.spyOn(console, 'error').mockImplementation(() => {})
  answers = {
    'files/dl': [folder('Pack', '/media/dl'), folder('Extras', '/media/dl')],
    'files/series': [folder('Test Show', '/media/series')],
    'files/series?subpath=Test Show': [file('S01E01.mkv', '/media/series/Test Show')],
  }
  page = await mountMediaManager(answers)
})
afterEach(() => {
  page.unmount()
  vi.restoreAllMocks()
})

const messages = () => useToast().toasts.value.map(toast => toast.message)
const list = () => document.querySelector('.mm-file-list')
const row = name =>
  [...document.querySelectorAll('.mm-file-row')].find(
    r => r.querySelector('.mm-fname').title === name,
  )
const shown = () => list().textContent.replace(/\s+/g, ' ').trim()

async function click(element) {
  element.click()
  await flushPromises()
}
async function open(name, content) {
  if (content) answers[`files/dl?subpath=${name}`] = content
  row(name).dispatchEvent(new MouseEvent('click', { bubbles: true, detail: 2 }))
  await flushPromises()
}

describe('MediaManagerView — a folder with nothing to show', () => {
  it('is said empty when it is', async () => {
    await open('Pack', [])

    expect(shown()).toBe(TEXTS.noFiles)
  })

  it('says how much the list leaves out', async () => {
    await open('Pack', { items: [], hidden: 6 })

    expect(shown()).toBe(text('onlyHidden', 1, { count: 6 }))
  })

  it.each([
    ['the server refuses', { error: 'permission_denied' }, 'Permission refusée'],
    [
      'the request fails',
      () => {
        throw new Error('http_500')
      },
      TEXTS.errors.failed,
    ],
  ])('says it could not be read when %s, and tries again', async (_name, answer, reason) => {
    await open('Pack', answer)
    expect(list().querySelector('[role="alert"]')).not.toBeNull()
    expect(shown()).toBe(`${TEXTS.listUnreadable}${reason} ${TEXTS.retry}`)

    answers['files/dl?subpath=Pack'] = [file('Test Movie.mkv', '/media/dl/Pack')]
    await click(list().querySelector('button'))

    expect(row('Test Movie.mkv')).toBeDefined()
  })

  it('is not said empty when a refresh fails', async () => {
    answers['files/dl'] = { error: 'list_failed' }

    await loadFiles()
    await flushPromises()

    expect(shown()).toContain(TEXTS.listUnreadable)
  })

  it('is not said empty when the filter alone hides everything', async () => {
    const filter = document.querySelector('.mm-filter')
    filter.value = 'zzz'
    filter.dispatchEvent(new Event('input'))
    await flushPromises()

    expect(shown()).toBe(fr.common.noResults)
  })
})

describe('MediaManagerView — a folder shown in part', () => {
  it('counts what is missing next to what is listed', async () => {
    const missing = () => document.querySelector('.mm-hidden-count')
    expect(missing()).toBeNull()

    await open('Pack', { items: [file('Test Movie.mkv', '/media/dl/Pack')], hidden: 2 })

    expect(missing().textContent.trim()).toBe('+2')
    expect(missing().title).toBe(text('hiddenHint', 1, { count: 2 }))
  })
})

describe('MediaManagerView — "All"', () => {
  it('opens a folder in the tab it belongs to', async () => {
    toggleMultiCat()
    await flushPromises()

    await open('Test Show')

    expect(state.activeCat.value).toBe('series')
    expect(state.multiCatMode.value).toBe(false)
    expect(row('S01E01.mkv')).toBeDefined()
  })

  it('names the tabs it could not read', async () => {
    answers['files/movies'] = { error: 'permission_denied' }

    toggleMultiCat()
    await flushPromises()

    expect(messages()).toEqual([TEXTS.tabsUnreadable.replace('{names}', 'Movies')])
    expect(row('Test Show')).toBeDefined()
  })

  it('is not said empty when no tab could be read', async () => {
    for (const tab of ['dl', 'movies', 'series']) answers[`files/${tab}`] = { error: 'list_failed' }

    toggleMultiCat()
    await flushPromises()

    expect(shown()).toContain(TEXTS.listUnreadable)
  })
})

describe('MediaManagerView — coming back to the page', () => {
  it('opens the first tab at its root, not in the folder left open elsewhere', async () => {
    setCat('series')
    await flushPromises()
    await open('Test Show')
    page.unmount()

    page = await mountMediaManager(answers, { keepPlace: true })

    expect(state.activeCat.value).toBe('dl')
    expect(state.subPath.value).toBe('')
    expect(row('Pack')).toBeDefined()
  })
})

describe('MediaManagerView — deleting a folder', () => {
  const deleteRow = name => click(row(name).querySelector('.mm-row-del'))
  const questionFor = contents =>
    TEXTS.confirmDeleteFolder.replace('{name}', 'Pack').replace('{contents}', contents)

  it.each([
    ['none', { files: 0, hidden: 0 }, text('folderContents', 0, {})],
    ['videos only', { files: 3, hidden: 0 }, text('folderContents', 2, { count: 3 })],
    [
      'one the list leaves out',
      { files: 1, hidden: 1 },
      text('folderContentsHidden', 1, { count: 1 }),
    ],
    [
      'some the list leaves out',
      { files: 6, hidden: 4 },
      text('folderContentsHidden', 2, { count: 6, hidden: 4 }),
    ],
  ])('tells how many files go away: %s', async (_name, counted, contents) => {
    const asked = vi.fn(() => ({ ...counted, complete: true }))
    answers['folder-contents'] = asked

    await deleteRow('Pack')

    expect(asked).toHaveBeenCalledWith({ paths: ['/media/dl/Pack'] })
    expect(page.question()).toBe(questionFor(contents))
    expect(page.asked).toEqual([])
  })

  it('says that a part could not be read', async () => {
    answers['folder-contents'] = { files: 1, hidden: 0, complete: false }

    await deleteRow('Pack')

    expect(page.question()).toBe(
      questionFor(`${text('folderContents', 1, { count: 1 })} ${TEXTS.folderContentsPartial}`),
    )
  })

  it('says that nothing could be checked, rather than nothing at all', async () => {
    answers['folder-contents'] = () => {
      throw new Error('http_500')
    }

    await deleteRow('Pack')

    expect(page.question()).toBe(questionFor(TEXTS.folderContentsUnknown))
  })

  it('counts the ticked folders together', async () => {
    const asked = vi.fn(() => ({ files: 9, hidden: 2, complete: true }))
    answers['folder-contents'] = asked
    state.checked.value = new Set([0, 1])

    await page.press('Delete')

    expect(asked).toHaveBeenCalledWith({ paths: ['/media/dl/Extras', '/media/dl/Pack'] })
    expect(page.question()).toBe(
      `${TEXTS.confirmDeleteBatch.replace('{count}', 2)} ${text('folderContentsHidden', 2, { count: 9, hidden: 2 })}`,
    )
  })

  it('counts nothing for files', async () => {
    const asked = vi.fn(() => ({}))
    answers['folder-contents'] = asked
    await open('Pack', [file('Test Movie.mkv', '/media/dl/Pack')])

    await deleteRow('Test Movie.mkv')

    expect(asked).not.toHaveBeenCalled()
    expect(page.question()).toBe(TEXTS.confirmDelete.replace('{name}', 'Test Movie.mkv'))
  })
})

describe('MediaManagerView — files taken out of ticked folders', () => {
  const extract = () => click([...document.querySelectorAll('.mm-toolbar .mm-btn-accent')].at(-1))

  beforeEach(async () => {
    await open('Pack', [folder('S01', '/media/dl/Pack')])
    state.checked.value = new Set([0])
    await flushPromises()
  })

  it.each([
    [{ items: [], hidden: 0 }, TEXTS.noFilesInSubfolders],
    [{ items: [], hidden: 1 }, text('onlyHiddenInFolders', 0, { count: 1 })],
    [{ error: 'permission_denied' }, text('foldersUnreadable', 0, { count: 1 })],
  ])('says why there is none: %o', async (content, message) => {
    answers['files/dl?subpath=Pack/S01'] = content

    await extract()

    expect(messages()).toEqual([message])
    expect(page.asked).toEqual([])
  })

  it('says what stayed behind', async () => {
    answers['files/dl?subpath=Pack/S01'] = {
      items: [file('S01E01.mkv', '/media/dl/Pack/S01')],
      hidden: 3,
    }

    await extract()

    expect(page.asked.map(([route]) => route)).toEqual(['move'])
    expect(messages()).toContain(text('leftInFolders', 1, { count: 3 }))
  })

  it('gives the same reasons when it only names the files', async () => {
    answers['files/dl?subpath=Pack/S01'] = { items: [], hidden: 2 }
    state.selectedTmdb.value = { id: 1, title: 'Test Movie', type: 'movie', year: '2020' }
    await flushPromises()

    await click(document.querySelector('.mm-center-actions .mm-btn-full'))

    expect(messages()).toEqual([text('onlyHiddenInFolders', 1, { count: 2 })])
  })
})

describe('MediaManagerView — the move window', () => {
  it('says that a folder could not be read', async () => {
    await click(row('Pack').querySelector('.mm-row-move'))
    answers['files/movies'] = { error: 'permission_denied' }

    await click(document.querySelectorAll('.mv-cat-row')[1])

    expect(messages()).toEqual([fr.common.apiError.permission_denied])
  })
})

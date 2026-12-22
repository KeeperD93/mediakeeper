/**
 * A folder is called empty only when it is: what the list leaves out is
 * counted, and a folder that could not be read says so.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import fr from '@/locales/fr.json'
import * as state from '@/composables/mediaManagerState'
import { loadFiles, toggleMultiCat } from '@/composables/mediaManagerNavigation'
import {
  click,
  enter,
  file,
  folder,
  hold,
  messages,
  mountMediaManager,
  row,
  text,
} from './mediaManagerPage'

const TEXTS = fr.mediaManager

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

const list = () => document.querySelector('.mm-file-list')
const shown = () => list().textContent.replace(/\s+/g, ' ').trim()

async function open(name, content) {
  if (content) answers[`files/dl?subpath=${name}`] = content
  await enter(name)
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

  it('says that one of several folders could not be read, the others extracted', async () => {
    answers['files/dl?subpath=Pack'] = ['S01', 'S02'].map(n => folder(n, '/media/dl/Pack'))
    answers['files/dl?subpath=Pack/S01'] = [file('S01E01.mkv', '/media/dl/Pack/S01')]
    answers['files/dl?subpath=Pack/S02'] = { error: 'permission_denied' }
    await loadFiles()
    state.checked.value = new Set([0, 1])
    await flushPromises()

    await extract()

    expect(page.asked).toHaveLength(1)
    expect(messages()).toContain(text('foldersUnreadable', 0, { count: 1 }))
  })

  it('says so too when it only names the files', async () => {
    answers['files/dl?subpath=Pack/S01'] = {
      items: [file('E01.mkv', '/media/dl/Pack/S01'), folder('Extras', '/media/dl/Pack/S01')],
      hidden: 0,
    }
    answers['files/dl?subpath=Pack/S01/Extras'] = { error: 'permission_denied' }
    state.selectedTmdb.value = { id: 1, title: 'Test Movie', type: 'movie', year: '2020' }
    await flushPromises()

    await click(document.querySelector('.mm-center-actions .mm-btn-full'))

    expect(state.newNames.value).toHaveLength(1)
    expect(messages()).toEqual([text('foldersUnreadable', 0, { count: 1 })])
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

  it('says nothing of a tab left before it failed', async () => {
    const release = hold(answers, 'files/movies', { error: 'permission_denied' })
    await click(row('Pack').querySelector('.mm-row-move'))
    const tabs = document.querySelectorAll('.mv-cat-row')
    await click(tabs[1])
    await click(tabs[2])

    await release()

    expect(messages()).toEqual([])
    expect(state.moveFolders.value.map(f => f.name)).toEqual(['Test Show'])
  })
})

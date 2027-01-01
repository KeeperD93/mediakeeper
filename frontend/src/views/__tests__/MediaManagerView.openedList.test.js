/**
 * The files of several folders listed together stay listed: a file deleted leaves its row alone,
 * and the list is sorted, filtered or read again as it is, until the user opens something else.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import * as state from '@/composables/mediaManagerState'
import { applyFilter, loadFiles, sortLeft } from '@/composables/mediaManagerNavigation'
import { doMatch } from '@/composables/mediaManagerMatch'
import { execRename, startRename } from '@/composables/mediaManagerRename'
import {
  click,
  enter,
  file,
  folder,
  hold,
  listed,
  mountMediaManager,
  row,
  tick,
} from './mediaManagerPage'

const SHOW = '/media/dl/Test Show'
const ALL = ['1 A.mkv', '2 B.mkv', '10 C.mkv', '1 D.mkv', '2 E.mkv']

let answers
let page

beforeEach(async () => {
  vi.spyOn(console, 'error').mockImplementation(() => {})
  const episodes = (season, names) => names.map(name => file(name, `${SHOW}/Season ${season}`))
  answers = {
    'files/dl': [folder('Test Show', '/media/dl')],
    'files/dl?subpath=Test Show': [folder('Season 1', SHOW), folder('Season 2', SHOW)],
    'files/dl?subpath=Test Show/Season 1': episodes(1, ALL.slice(0, 3)),
    'files/dl?subpath=Test Show/Season 2': episodes(2, ALL.slice(3)),
    'tmdb/tv/5/season/1?language=fr-FR': [1, 2, 10].map(number => ({ number, name: `T${number}` })),
    'tmdb/tv/5/season/2?language=fr-FR': [1, 2].map(number => ({ number, name: `T${number}` })),
  }
  page = await mountMediaManager(answers)
  state.searchType.value = 'tv'
  await enter('Test Show')
  await tick('Season 1')
  await tick('Season 2')
  state.selectedTmdb.value = { id: 5, title: 'Test Show', type: 'tv' }
  await doMatch()
  await flushPromises()
})
afterEach(() => {
  page.unmount()
  vi.restoreAllMocks()
})

const listings = () =>
  fetch.mock.calls.filter(([url]) => String(url).includes('/api/media/files/')).length
const ticked = () => [...state.checked.value].map(i => state.filtered.value[i].name)
async function deleteRow(name) {
  await click(row(name).querySelector('.mm-row-del'))
  await click('.mk-confirm-btn-confirm')
}

describe('MediaManagerView — the files of several folders', () => {
  it('stay listed when one is deleted, which takes its own name along', async () => {
    expect(listed()).toEqual(ALL)
    const read = listings()

    await deleteRow('2 B.mkv')

    const left = ALL.filter(name => name !== '2 B.mkv')
    expect(listed()).toEqual(left)
    expect(ticked()).toEqual(left)
    expect(state.newNames.value.map(one => one.oldName)).toEqual(left)
    // Read again, the list would go back to its top.
    expect(listings()).toBe(read)
  })

  it('are read once more when the list was on its way during the deletion', async () => {
    const season = 'files/dl?subpath=Test Show/Season 1'
    const before = answers[season]
    await click(row('2 B.mkv').querySelector('.mm-row-del'))
    const release = hold(answers, season, before)
    loadFiles()
    await flushPromises()
    answers[season] = before.filter(one => one.name !== '2 B.mkv')

    await click('.mk-confirm-btn-confirm')
    await release()
    await flushPromises()

    expect(listed()).toEqual(ALL.filter(name => name !== '2 B.mkv'))
  })

  it('are read again when a deletion failed', async () => {
    answers['delete-batch'] = { results: [{ error: 'delete_failed' }] }

    await deleteRow('2 B.mkv')

    expect(listed()).toEqual(ALL)
  })

  it('stay listed, season by season, when sorted, filtered or read again', async () => {
    sortLeft('name-desc')
    await flushPromises()
    expect(listed()).toEqual([...ALL].reverse())

    sortLeft('name-asc')
    state.filterQuery.value = 'mkv'
    applyFilter()
    await flushPromises()
    expect(listed()).toEqual(ALL)

    await loadFiles()
    await flushPromises()
    expect(listed()).toEqual(ALL)
  })

  it('stay listed under their new names once some were renamed', async () => {
    const renamed = 'Test Show - S01E01 - T1.mkv'
    answers['rename-batch'] = ({ items }) =>
      items.map(({ new_name }) => ({ success: true, new_path: `${SHOW}/Season 1/${new_name}` }))
    answers['files/dl?subpath=Test Show/Season 1'] = [renamed, '2 B.mkv', '10 C.mkv'].map(name =>
      file(name, `${SHOW}/Season 1`),
    )
    state.newNames.value = state.newNames.value.slice(0, 1)

    startRename()
    await execRename()
    await flushPromises()

    expect(listed()).toEqual(['2 B.mkv', '10 C.mkv', renamed, '1 D.mkv', '2 E.mkv'])
  })

  it('give way to their folder once it is opened from the path', async () => {
    await click([...document.querySelectorAll('.mm-crumb')].at(-1))

    expect(listed()).toEqual(['Season 1', 'Season 2'])
  })

  it.each([
    ['none is left', () => []],
    [
      'one of the folders has another name',
      () => {
        throw new Error('http_404')
      },
    ],
  ])('give way to their folder when %s', async (_why, answer) => {
    answers['files/dl?subpath=Test Show/Season 1'] = answer
    answers['files/dl?subpath=Test Show/Season 2'] = []

    await loadFiles()
    await flushPromises()

    expect(listed()).toEqual(['Season 1', 'Season 2'])
    expect(document.querySelector('.mm-parent-hint')).toBeNull()
  })

  it('give way to their folder when the last one is deleted', async () => {
    for (const name of ALL.slice(0, 4)) await deleteRow(name)
    answers['files/dl?subpath=Test Show/Season 1'] = []
    answers['files/dl?subpath=Test Show/Season 2'] = []

    await deleteRow('2 E.mkv')

    expect(listed()).toEqual(['Season 1', 'Season 2'])
  })
})

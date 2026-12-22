/** What is let go is what was picked up, all of it, and nothing once the drag is over. */
import { describe, it, expect, beforeEach, afterEach } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import * as state from '@/composables/mediaManagerState'
import { loadFiles, toggleMultiCat } from '@/composables/mediaManagerNavigation'
import {
  click,
  file,
  fire,
  folder,
  hold,
  listed,
  mountMediaManager,
  row,
  tick,
} from './mediaManagerPage'

const SHOW = folder('Test Show', '/media/dl')
const EPISODES = [1, 2, 3].map(n => file(`S01E0${n}.mkv`, '/media/dl'))

let answers
let page

beforeEach(async () => {
  answers = {
    'files/dl': [SHOW, folder('Extras', '/media/dl'), ...EPISODES],
    'files/series': [file('Ran.mkv', '/media/series')],
    move: { success: true },
  }
  page = await mountMediaManager(answers)
})
afterEach(() => page.unmount())

const pickUp = name => fire(row(name), 'dragstart')
const letGoOnFolder = name => fire(row(name), 'drop')
const letGoOnTab = i => fire(document.querySelectorAll('.mm-tab')[i], 'drop')
const moved = () => page.asked.map(([, body]) => [body.src_path, body.dest_folder])

async function reload(items) {
  answers['files/dl'] = items
  await loadFiles()
  await flushPromises()
}

describe('MediaManagerView — dragging files', () => {
  it('moves the one picked up, though the list reloads on the way', async () => {
    await pickUp('S01E02.mkv')
    await reload([SHOW, EPISODES[1], EPISODES[2]])

    await letGoOnFolder('Test Show')

    expect(moved()).toEqual([['/media/dl/S01E02.mkv', '/media/dl/Test Show']])
  })

  it.each([
    ['a name is dragged instead', () => fire(document.querySelector('.mm-new-row'), 'dragstart')],
    ['the mouse is pressed again', () => fire(document.body, 'mousedown')],
  ])('holds nothing any more once %s', async (_name, next) => {
    await pickUp('S01E02.mkv')
    await reload([SHOW, ...EPISODES])
    state.newNames.value = [{ name: 'A.mkv', ext: 'mkv', path: '', oldName: '' }]
    await flushPromises()

    await next()
    await letGoOnFolder('Test Show')

    expect(moved()).toEqual([])
  })

  it('moves everything ticked, folders included', async () => {
    await tick('Extras')
    await tick('S01E01.mkv')
    await pickUp('Extras')

    await letGoOnTab(1)

    expect(moved()).toEqual([
      ['/media/dl/Extras', '/media/movies'],
      ['/media/dl/S01E01.mkv', '/media/movies'],
    ])
  })

  it('moves the others into a ticked folder, not that folder', async () => {
    await tick('Test Show')
    await tick('S01E01.mkv')
    await pickUp('S01E01.mkv')

    await letGoOnFolder('Test Show')

    expect(moved()).toEqual([['/media/dl/S01E01.mkv', '/media/dl/Test Show']])
  })

  it('moves nothing onto itself', async () => {
    await pickUp('Test Show')

    await letGoOnFolder('Test Show')

    expect(moved()).toEqual([])
  })

  it('moves, from "All", to the tab that was open before', async () => {
    toggleMultiCat()
    await flushPromises()
    await pickUp('Ran.mkv')

    await letGoOnTab(0)

    expect(moved()).toEqual([['/media/series/Ran.mkv', '/media/dl']])
  })
})

describe('MediaManagerView — a file let go on a search result', () => {
  const letGoOnResult = () => fire(document.querySelector('.mm-tmdb-card'), 'drop')
  const named = () => state.newNames.value.map(n => [n.oldName, n.name])

  it('names that file only', async () => {
    await tick('S01E01.mkv')
    state.tmdbResults.value = [{ id: 1, title: 'Test Movie', year: '2020', type: 'movie' }]
    await flushPromises()
    await pickUp('S01E02.mkv')

    await letGoOnResult()

    expect(named()).toEqual([['S01E02.mkv', 'Test Movie (2020).mkv']])
  })

  it('waits for the seasons of a series', async () => {
    answers['tmdb/tv/1/seasons?language=fr-FR'] = [{ number: 1, episodes: 3 }]
    answers['tmdb/tv/1/season/1?language=fr-FR'] = [{ number: 3, name: 'Pilot' }]
    state.searchType.value = 'tv'
    state.tmdbResults.value = [{ id: 1, title: 'Test Show', type: 'tv' }]
    await flushPromises()
    await pickUp('S01E03.mkv')

    await letGoOnResult()

    expect(named()).toEqual([['S01E03.mkv', 'Test Show - S01E03 - Pilot.mkv']])
  })

  it('names no other when the list reloads before the seasons are known', async () => {
    const release = hold(answers, 'tmdb/tv/1/seasons?language=fr-FR', [{ number: 1, episodes: 3 }])
    answers['tmdb/tv/1/season/1?language=fr-FR'] = [{ number: 3, name: 'Pilot' }]
    state.searchType.value = 'tv'
    state.tmdbResults.value = [{ id: 1, title: 'Test Show', type: 'tv' }]
    await flushPromises()
    await pickUp('S01E03.mkv')
    await letGoOnResult()
    await reload([SHOW, ...EPISODES])

    await release()

    expect(named()).toEqual([['S01E03.mkv', 'Test Show - S01E03 - Pilot.mkv']])
  })

  it('leaves the names asked for since, once its seasons are known', async () => {
    const release = hold(answers, 'tmdb/tv/1/seasons?language=fr-FR', [{ number: 1, episodes: 3 }])
    answers['tmdb/tv/1/season/1?language=fr-FR'] = [{ number: 1, name: 'Pilot' }]
    state.searchType.value = 'tv'
    state.tmdbResults.value = [{ id: 1, title: 'Test Show', type: 'tv' }]
    await flushPromises()
    await pickUp('S01E03.mkv')
    await letGoOnResult()
    await click('.mm-season-panel .mm-btn-accent')
    const added = named()
    expect(added).toHaveLength(1)

    await release()

    expect(named()).toEqual(added)
  })

  it('names nothing when the file has left the list, or nothing was held', async () => {
    state.tmdbResults.value = [{ id: 1, title: 'Test Movie', year: '2020', type: 'movie' }]
    await flushPromises()
    await letGoOnResult()
    await pickUp('S01E02.mkv')
    state.filtered.value = state.filtered.value.filter(f => f.name !== 'S01E02.mkv')
    await flushPromises()

    await letGoOnResult()

    expect(named()).toEqual([])
    expect(listed()).toHaveLength(4)
  })
})

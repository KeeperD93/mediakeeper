/**
 * A search or a generation still under way when the user has moved on brings
 * nothing: neither names, nor the film or the series of another folder.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import * as state from '@/composables/mediaManagerState'
import { setCat, toggleMultiCat } from '@/composables/mediaManagerNavigation'
import { doSearch } from '@/composables/mediaManagerTmdb'
import { click, enter, file, folder, hold, mountMediaManager, tick } from './mediaManagerPage'
import { usualNames } from './usualNames'

const search = (type, query) => `tmdb/search/${type}?q=${query}&language=fr-FR`
const film = (id, title) => ({ id, title, year: '2020', type: 'movie' })

let answers
let page

beforeEach(async () => {
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
  answers = {
    'files/dl': [file('alien.mkv', '/media/dl'), file('heat.mkv', '/media/dl')],
    'files/series': [folder('Show A', '/media/series'), folder('Show B', '/media/series')],
    'files/series?subpath=Show A': [folder('Saison 01', '/media/series/Show A')],
    'files/series?subpath=Show B': [folder('Saison 01', '/media/series/Show B')],
    [search('movie', 'alien')]: [film(1, 'Alien')],
    [search('movie', 'heat')]: [film(2, 'Heat')],
  }
  page = await mountMediaManager(answers)
  state.searchType.value = 'movie'
})
afterEach(() => {
  page.unmount()
  vi.useRealTimers()
})

// The page searches by itself a moment after the last tick.
async function letItSearch() {
  await vi.advanceTimersByTimeAsync(600)
  await flushPromises()
}

describe('MediaManagerView — a search answered late', () => {
  it('does not keep the film of the file ticked before', async () => {
    const release = hold(answers, search('movie', 'alien'), [film(1, 'Alien')])
    await tick('alien.mkv')
    await letItSearch()
    await tick('alien.mkv')
    await tick('heat.mkv')

    await release()
    await letItSearch()

    expect(state.selectedTmdb.value.title).toBe('Heat')
  })

  it('does not bring the series of the folder that was open before', async () => {
    state.searchType.value = 'tv'
    setCat('series')
    await flushPromises()
    const release = hold(answers, search('tv', 'Show A'), [{ id: 3, title: 'Show A', type: 'tv' }])
    await enter('Show A')
    await letItSearch()
    await page.press('Backspace')
    await enter('Show B')

    await release()

    expect(state.selectedTmdb.value).toBeNull()
    expect(state.tmdbResults.value).toEqual([])
  })

  it('does not replace the results of the search made since', async () => {
    const release = hold(answers, search('movie', 'alien'), [film(1, 'Alien')])
    const first = doSearch(false, 'alien')
    await doSearch(false, 'heat')

    await release()
    await first

    expect(state.tmdbResults.value.map(r => r.title)).toEqual(['Heat'])
  })

  it('does not replace the seasons of the series picked since', async () => {
    const seasons = id => `tmdb/tv/${id}/seasons?language=fr-FR`
    const release = hold(answers, seasons(1), [{ number: 9, episodes: 1 }])
    answers[seasons(2)] = [{ number: 1, episodes: 3 }]
    state.tmdbResults.value = [1, 2].map(id => ({ id, title: `Show ${id}`, type: 'tv' }))
    await flushPromises()
    const cards = document.querySelectorAll('.mm-tmdb-card')
    await click(cards[0])
    await click(cards[1])

    await release()

    expect(state.seasons.value.map(s => s.number)).toEqual([1])
  })
})

describe('MediaManagerView — names still being generated', () => {
  let release

  beforeEach(async () => {
    release = hold(answers, 'naming/write', usualNames)
    await tick('alien.mkv')
    state.selectedTmdb.value = film(1, 'Alien')
    await flushPromises()
    await click('.mm-center-actions .mm-btn-full')
  })

  it.each([
    ['another tab is opened', () => setCat('series')],
    ['"All" is opened', () => toggleMultiCat()],
    ['the names are cleared', () => click('.mm-toolbar--between .mm-btn-sm:last-child')],
    [
      'the page is left and opened again',
      () => {
        page.leave()
        return page.comeBack()
      },
    ],
  ])('do not show once %s', async (_name, move) => {
    await move()
    await flushPromises()

    await release()

    expect(state.newNames.value).toEqual([])
  })

  it('do not show either when they are those of a series', async () => {
    const releaseEpisodes = hold(answers, 'tmdb/tv/3/season/1?language=fr-FR', [
      { number: 1, name: 'Pilot' },
    ])
    state.searchType.value = 'tv'
    state.selectedTmdb.value = { id: 3, title: 'Show A', type: 'tv' }
    state.currentSeason.value = 1
    await flushPromises()
    await click('.mm-center-actions .mm-btn-full')
    setCat('series')
    await flushPromises()

    await releaseEpisodes()

    expect(state.newNames.value).toEqual([])
  })

  it('show when nothing changed', async () => {
    await release()

    expect(state.newNames.value.map(n => n.name)).toEqual(['Alien (2020).mkv'])
  })
})

describe('MediaManagerView — names already proposed', () => {
  it('go away with the folder they were for', async () => {
    setCat('series')
    await flushPromises()
    await enter('Show A')
    state.newNames.value = [{ name: 'A.mkv', ext: 'mkv', path: '/media/series/Show A/a.mkv' }]
    await flushPromises()

    await click('.mm-crumb')

    expect(state.newNames.value).toEqual([])
  })
})

describe('MediaManagerView — a season added before its folder is opened', () => {
  const SEASON = 'tmdb/tv/3/season/1?language=fr-FR'
  const PILOT = [{ number: 1, name: 'Pilot' }]
  const addSeason = () => click('.mm-season-panel .mm-btn-accent')

  beforeEach(async () => {
    answers[SEASON] = PILOT
    setCat('series')
    await flushPromises()
    state.searchType.value = 'tv'
    state.selectedTmdb.value = { id: 3, title: 'Show A', type: 'tv' }
    state.currentSeason.value = 1
    state.showSeasonPanel.value = true
    await flushPromises()
  })

  it('is still there in it', async () => {
    await addSeason()

    await enter('Show A')

    expect(state.newNames.value.map(n => n.name)).toEqual(['Show A - S01E01 - Pilot.mkv'])
  })

  it('comes all the same when its episodes are known afterwards', async () => {
    const release = hold(answers, SEASON, PILOT)
    await addSeason()
    await enter('Show A')

    await release()

    expect(state.newNames.value.map(n => n.name)).toEqual(['Show A - S01E01 - Pilot.mkv'])
  })
})

describe('MediaManagerView — Delete in the folder opened during a generation', () => {
  it('works at once: the names given up are not waited for', async () => {
    hold(answers, 'naming/write', { names: ['Alien.mkv'] })
    await tick('alien.mkv')
    state.selectedTmdb.value = film(1, 'Alien')
    await flushPromises()
    await click('.mm-center-actions .mm-btn-full')
    setCat('series')
    await flushPromises()
    await tick('Show B')
    document.activeElement.blur()

    await page.press('Delete')

    expect(page.question().items).toEqual(['Show B (dossier)'])
  })
})

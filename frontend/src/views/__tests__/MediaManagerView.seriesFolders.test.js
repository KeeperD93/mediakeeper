/**
 * From the folder of a series to those of its seasons: the series stays chosen, at the season
 * opened. A season opened first is searched for by the folder above.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import * as state from '@/composables/mediaManagerState'
import { setCat } from '@/composables/mediaManagerNavigation'
import { enter, file, folder, mountMediaManager, tick } from './mediaManagerPage'

const SERIES = '/media/series'
const SHOW = `${SERIES}/Test Show (2005)`
const OF_2005 = { id: 5, title: 'Test Show', year: '2005', type: 'tv' }
const OF_1963 = { id: 63, title: 'Test Show', year: '1963', type: 'tv' }
const OTHER = { id: 7, title: 'Other', year: '2014', type: 'tv' }

let page

beforeEach(async () => {
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
  const numbered = [1, 2, 10].map(number => ({ number, episodes: 3 }))
  page = await mountMediaManager({
    'files/series': [folder('Test Show (2005)', SERIES), folder('Other S02', SERIES)],
    'files/series?subpath=Test Show (2005)': [
      folder('Saison 01', SHOW),
      folder('Saison 02', SHOW),
      folder('Test Show Saison 10', SHOW),
      folder('Saison 30', SHOW),
    ],
    'files/series?subpath=Test Show (2005)/Saison 02': [
      file('Épisode 1 Alpha.mkv', `${SHOW}/Saison 02`),
      file('02 - Beta.mkv', `${SHOW}/Saison 02`),
      file('Test.Show.S02E03.mkv', `${SHOW}/Saison 02`),
      file('Other.S02E04.mkv', `${SHOW}/Saison 02`),
    ],
    'tmdb/search/tv?q=Test Show&language=fr-FR': [OF_1963, OF_2005],
    'tmdb/search/tv?q=Test Show&language=fr-FR&year=2005': [OF_2005],
    'tmdb/search/tv?q=Other&language=fr-FR': [OTHER],
    'tmdb/tv/5/seasons?language=fr-FR': numbered,
    'tmdb/tv/7/seasons?language=fr-FR': numbered,
    'tmdb/tv/63/seasons?language=fr-FR': numbered,
  })
  state.searchType.value = 'tv'
  setCat('series')
  await flushPromises()
})
afterEach(() => {
  page.unmount()
  vi.useRealTimers()
})

// The page searches by itself a moment after the last click.
async function letItSearch() {
  await vi.advanceTimersByTimeAsync(600)
  await flushPromises()
}
// As a mouse does: the first click of the two ticks the folder.
async function open(name) {
  await tick(name)
  await enter(name)
}
const chosen = () => [state.selectedTmdb.value?.id, state.currentSeason.value]

describe('MediaManagerView — the series of a season', () => {
  it('stays chosen when one of its seasons is opened', async () => {
    await open('Test Show (2005)')
    await letItSearch()
    expect(chosen()).toEqual([5, 1])

    await open('Saison 02')

    expect(chosen()).toEqual([5, 2])
    expect(state.showSeasonPanel.value).toBe(true)
    await letItSearch()
    expect(chosen()).toEqual([5, 2])
  })

  it('stays the one corrected by hand', async () => {
    await open('Test Show (2005)')
    await letItSearch()
    state.selectedTmdb.value = OF_1963

    await open('Saison 02')
    await letItSearch()

    expect(chosen()).toEqual([63, 2])
  })

  it('stays when the folder of the season says the series again', async () => {
    await open('Test Show (2005)')
    await letItSearch()

    await open('Test Show Saison 10')
    await letItSearch()

    expect(chosen()).toEqual([5, 10])
  })

  it('stays, where it was, for a season TMDB does not know', async () => {
    await open('Test Show (2005)')
    await letItSearch()

    await open('Saison 30')
    await letItSearch()

    expect(chosen()).toEqual([5, 1])
  })

  it('is the folder above when the season is opened before the search', async () => {
    await open('Test Show (2005)')
    await open('Saison 02')
    await letItSearch()

    expect(chosen()).toEqual([5, 2])
    expect(document.getElementById('tmdb-q-vue').value).toBe('Test Show')
  })

  it('is left for that of another folder', async () => {
    await tick('Test Show (2005)')
    await letItSearch()
    expect(chosen()).toEqual([5, 1])

    await open('Other S02')
    await letItSearch()

    expect(chosen()).toEqual([7, 2])
  })

  it('is searched for at the season of the folder ticked', async () => {
    await tick('Other S02')
    await letItSearch()

    expect(chosen()).toEqual([7, 2])
  })

  it('follows the folder ticked, unless all its seasons were chosen', async () => {
    await open('Test Show (2005)')
    await letItSearch()

    await tick('Saison 02')
    expect(chosen()).toEqual([5, 2])

    state.currentSeason.value = null
    await tick('Test Show Saison 10')
    expect(chosen()).toEqual([5, null])
  })

  it.each(['Épisode 1 Alpha.mkv', '02 - Beta.mkv', 'Test.Show.S02E03.mkv'])(
    'is that of its episode "%s", ticked',
    async name => {
      await open('Test Show (2005)')
      await open('Saison 02')
      await tick(name)
      await letItSearch()
      expect(chosen()).toEqual([5, 2])

      await tick(name)

      expect(chosen()).toEqual([5, 2])
    },
  )

  it('is left for that of an episode of another series', async () => {
    await open('Test Show (2005)')
    await open('Saison 02')
    await letItSearch()

    await tick('Other.S02E04.mkv')
    await letItSearch()

    expect(chosen()).toEqual([7, 2])
  })
})

/** A file gets the name of its own episode: past a hundred of them, or when it does not tell its season. */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import * as state from '@/composables/mediaManagerState'
import { episodeOf, numbersInName } from '@/composables/mediaManagerHelpers'
import { doMatch } from '@/composables/mediaManagerMatch'

describe('the numbers a name carries', () => {
  it.each([
    ['Test.Show.S01E07.mkv', 1, 7],
    ['Test.Show.S01E100.1080p.mkv', 1, 100],
    ['Test.Show.s21e1015.mkv', 21, 1015],
    ['Test Show 1x02.mkv', 1, 2],
    ['1x100 Test.mkv', 1, 100],
    ['Test Movie 1920x1080.mkv', null, null],
    ['Test Movie 2019.mkv', null, null],
    [undefined, null, null],
  ])('%s', (name, season, episode) => {
    expect(numbersInName(name)).toEqual({ season, episode })
  })
})

describe('the episode a name carries, with its season or without', () => {
  it.each([
    ['Test.Show.S02E07.mkv', 2, 7],
    ['Episode 1.mkv', null, 1],
    ['Episode 10.mkv', null, 10],
    ['Test Show - épisode 12 - Title.mkv', null, 12],
    ['Test Show \u0045\u0301pisode 12.mkv', null, 12],
    ['Test.Show.Ep.07.1080p.mkv', null, 7],
    ['Test Show Folge 9.mkv', null, 9],
    ['Test Show Capítulo 14.mkv', null, 14],
    ['Show.E101.mkv', null, 101],
    ['TestShowE05.mkv', null, 5],
    ['[Group] Test Show - 03 [1080p].mkv', null, 3],
    ['Test Show - 03 - Title.mkv', null, 3],
    ['Test Show 04.mkv', null, 4],
    ['05.mkv', null, 5],
    ['06 - Title.mkv', null, 6],
    ['9-1-1 - 05.mkv', null, 5],
    ['Test Show 2019.mkv', null, null],
    ['Test Show 1080p DTS 5.1.mkv', null, null],
    ['Test Movie-E 2008.mkv', null, null],
    ['Title.mkv', null, null],
    [undefined, null, null],
  ])('%s', (name, season, episode) => {
    expect(episodeOf(name)).toEqual({ season, episode })
  })
})

describe('naming a season', () => {
  const file = name => ({ name, path: `/media/series/${name}`, type: 'file' })

  beforeEach(() => {
    const episodes = Array.from({ length: 130 }, (_, n) => ({
      number: n + 1,
      name: `Title ${n + 1}`,
    }))
    vi.stubGlobal(
      'fetch',
      vi.fn(
        async url =>
          new Response(JSON.stringify(/\/season\/1\b/.test(String(url)) ? episodes : [])),
      ),
    )
    state.searchType.value = 'tv'
    state.selectedTmdb.value = { id: 95, title: 'Test Show', year: '2020' }
    state.currentSeason.value = null
    state.newNames.value = []
  })
  afterEach(() => vi.unstubAllGlobals())

  it('gives each file its own episode, in any order', async () => {
    const names = ['Show.S01E130.mkv', 'Show.S01E099.mkv', 'Show.S01E100.mkv', 'Show.E101.mkv']
    state.filtered.value = names.map(file)
    state.checked.value = new Set(names.keys())

    await doMatch()

    expect(state.newNames.value.map(one => one.name)).toEqual([
      'Test Show - S01E130 - Title 130.mkv',
      'Test Show - S01E99 - Title 99.mkv',
      'Test Show - S01E100 - Title 100.mkv',
      'Test Show - S01E101 - Title 101.mkv',
    ])
  })

  async function named(...names) {
    state.filtered.value = names.map(file)
    state.checked.value = new Set(names.keys())
    await doMatch()
    return state.newNames.value.map(one => [one.name, one.mismatch])
  }

  it('reads the number of a file that does not tell its season', async () => {
    expect(
      await named('Episode 1.mkv', 'Episode 10.mkv', 'Episode 2.mkv', 'Show - 03.mkv'),
    ).toEqual([
      ['Test Show - S01E01 - Title 1.mkv', false],
      ['Test Show - S01E10 - Title 10.mkv', false],
      ['Test Show - S01E02 - Title 2.mkv', false],
      ['Test Show - S01E03 - Title 3.mkv', false],
    ])
  })

  it('says it is not sure of a name given by the place in the list', async () => {
    expect(await named('Alpha.mkv', 'Beta.mkv', 'Episode 400.mkv')).toEqual([
      ['Test Show - S01E01 - Title 1.mkv', true],
      ['Test Show - S01E02 - Title 2.mkv', true],
      ['Test Show - S01E03 - Title 3.mkv', true],
    ])
  })
})

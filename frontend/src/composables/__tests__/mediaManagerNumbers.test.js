/** Past a hundred episodes, a file still gets the name of its own episode. */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import * as state from '@/composables/mediaManagerState'
import { numbersInName } from '@/composables/mediaManagerHelpers'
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

describe('naming a long season', () => {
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
})

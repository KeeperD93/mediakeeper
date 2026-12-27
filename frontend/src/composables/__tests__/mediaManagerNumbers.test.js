/** A file gets the name of its own episode: past a hundred of them, or when it does not tell its season. */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import { nextTick } from 'vue'
import * as state from '@/composables/mediaManagerState'
import { bareEpisodes, episodeOf } from '@/composables/mediaManagerEpisodes'
import { numbersInName } from '@/composables/mediaManagerHelpers'
import { doMatch } from '@/composables/mediaManagerMatch'
import { dDrop, dStart, removeRight } from '@/composables/mediaManagerRename'
import MMRenamePanel from '@/components/media-manager/MMRenamePanel.vue'
import i18n from '@/i18n'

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

describe('the episode a name announces, with its season or without', () => {
  it.each([
    ['Test.Show.S02E07.mkv', 2, 7],
    ['Test.Show.S00E02.mkv', 0, 2],
    ['Episode 1.mkv', null, 1],
    ['Episode 10.mkv', null, 10],
    ['Test Show - épisode 12 - Title.mkv', null, 12],
    ['Test Show \u0045\u0301pisode 12.mkv', null, 12],
    ['Test.Show.Ep.07.1080p.mkv', null, 7],
    ['Test Show Folge 9.mkv', null, 9],
    ['Test Show Capítulo 14.mkv', null, 14],
    ['Season 2 Episode 7.mkv', 2, 7],
    ['Show.E101.mkv', null, 101],
    ['TestShowE05.mkv', null, 5],
    ['ShowE05 Part 2.mkv', null, 5],
    ['24 ShowE08.mkv', null, 8],
    ['[Show][E08][1080p].mkv', null, 8],
    ['Test Show (E09).mkv', null, 9],
    ['Test Show - 03.mkv', null, null],
    ['[Group] Test Show - 06 [E9F01234].mkv', null, null],
    ['Site19 - Title.mkv', null, null],
    ['Test Step 2.mkv', null, null],
    ['Test Movie-E 2008.mkv', null, null],
    ['Title.mkv', null, null],
    [undefined, null, null],
  ])('%s', (name, season, episode) => {
    expect(episodeOf(name)).toEqual({ season, episode })
  })
})

describe('the episodes a selection tells with bare numbers', () => {
  const inSeason = number => number >= 1 && number <= 24

  it.each([
    [
      ['05 - The Trap Part 1.mkv', '06 - The Trap Part 2.mkv'],
      [5, 6],
    ],
    [
      ['07 - Room 9.mkv', '08 - 12 Angry Men.mkv'],
      [7, 8],
    ],
    [
      ['02. Part 1.mkv', '03. Part 2.mkv'],
      [2, 3],
    ],
    [
      ['05.mkv', '06.mkv'],
      [5, 6],
    ],
    [
      ['[Group] Test Show - 03 [1080p].mkv', '[Group] Test Show - 10 [1080p].mkv'],
      [3, 10],
    ],
    [
      ['Test Show - 03 - Title.mkv', 'Test Show - 04 - Other 7.mkv'],
      [3, 4],
    ],
    [
      ['9-1-1 - 05.mkv', '9-1-1 - 06.mkv'],
      [5, 6],
    ],
    [
      ['24 - 01.mkv', '24 - 02.mkv'],
      [1, 2],
    ],
    [['1899 - 01.mkv'], [1]],
    [
      ['Test Show 04.mkv', 'Test Show 05.mkv'],
      [4, 5],
    ],
    [['13 Test Reasons 01 1080p.mkv', '13 Test Reasons 02 1080p.mkv'], null],
    [['1.02 Beta.mkv', '1.03 Gamma.mkv'], null],
    [['24.04.Title.mkv', '24.05.Title.mkv'], null],
    [['Test Show - 25.mkv', 'Test Show - 26.mkv'], null], // numbered since the first season
    [['Test Show - 03.mkv', 'Title.mkv'], null],
    [['Test Show 2019.mkv'], null],
    [['Test Show 1080p DTS 5.1.mkv'], null],
    [[], null],
  ])('%j', (names, episodes) => {
    expect(bareEpisodes(names, inSeason)).toEqual(episodes)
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
    expect(await named('Episode 1.mkv', 'Episode 10.mkv', 'Episode 2.mkv')).toEqual([
      ['Test Show - S01E01 - Title 1.mkv', false],
      ['Test Show - S01E10 - Title 10.mkv', false],
      ['Test Show - S01E02 - Title 2.mkv', false],
    ])
  })

  it('trusts a bare number that the rest of the selection confirms', async () => {
    expect(await named('05 - The Trap Part 1.mkv', '06 - The Trap Part 2.mkv')).toEqual([
      ['Test Show - S01E05 - Title 5.mkv', false],
      ['Test Show - S01E06 - Title 6.mkv', false],
    ])
    expect(await named('05 - The Trap.mkv')).toEqual([['Test Show - S01E05 - Title 5.mkv', true]])
  })

  it('says it is not sure of a guess, which takes no name a file announced', async () => {
    expect(await named('Alpha.mkv', 'Episode 1.mkv', 'Beta.mkv', 'Episode 400.mkv')).toEqual([
      ['Test Show - S01E02 - Title 2.mkv', true],
      ['Test Show - S01E01 - Title 1.mkv', false],
      ['Test Show - S01E03 - Title 3.mkv', true],
      ['Test Show - S01E04 - Title 4.mkv', true],
    ])
  })

  it('takes the title of each file from its own season', async () => {
    fetch.mockImplementation(async url => {
      const [, season] = String(url).match(/\/season\/(\d+)/)
      return new Response(JSON.stringify([{ number: 3, name: `Season ${season}` }]))
    })
    state.currentSeason.value = 1
    expect(await named('Show.S02E03.mkv', 'Episode 3.mkv', 'Show.S00E03.mkv')).toEqual([
      ['Test Show - S02E03 - Season 2.mkv', false],
      ['Test Show - S01E03 - Season 1.mkv', false],
      ['Test Show - S00E03 - Season 0.mkv', false],
    ])
  })

  it('keeps its doubts about the rows a moved name does not pass', async () => {
    await named('Alpha.mkv', 'Beta.mkv', 'Gamma.mkv', 'Delta.mkv')
    dStart(3)
    dDrop(2)
    expect(state.newNames.value.map(one => [one.oldName, one.name, one.mismatch])).toEqual([
      ['Alpha.mkv', 'Test Show - S01E01 - Title 1.mkv', true],
      ['Beta.mkv', 'Test Show - S01E02 - Title 2.mkv', true],
      ['Gamma.mkv', 'Test Show - S01E04 - Title 4.mkv', false],
      ['Delta.mkv', 'Test Show - S01E03 - Title 3.mkv', false],
    ])
  })

  describe('the check beside each row', () => {
    const warnings = panel =>
      panel.findAll('.mm-new-row').map(row => row.find('.mm-warn-badge').exists())

    it('tells of a name in front of another file, not of the rows after one taken out', async () => {
      await named('Episode 1.mkv', 'Episode 2.mkv', 'Episode 3.mkv')
      const panel = mount(MMRenamePanel, {
        global: { plugins: [i18n], mocks: { $t: i18n.global.t }, stubs: { teleport: true } },
      })
      expect(warnings(panel)).toEqual([false, false, false])

      dStart(0)
      dDrop(1)
      await nextTick()
      expect(warnings(panel)).toEqual([true, true, false])

      dStart(0)
      dDrop(1)
      removeRight(0)
      await nextTick()
      expect(warnings(panel)).toEqual([false, false])
    })
  })
})

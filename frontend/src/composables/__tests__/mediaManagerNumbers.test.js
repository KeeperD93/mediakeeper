/** A file gets the name of its own episode: past a hundred of them, or when it does not tell its season. */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import { nextTick } from 'vue'
import * as state from '@/composables/mediaManagerState'
import {
  bareEpisodes,
  episodeOf,
  filesFor,
  seasonOfFolder,
} from '@/composables/mediaManagerEpisodes'
import { cleanName, numbersInName } from '@/composables/mediaManagerHelpers'
import { doMatch } from '@/composables/mediaManagerMatch'
import { dDrop, dStart, pairedNames, removeRight } from '@/composables/mediaManagerRename'
import MMRenamePanel from '@/components/media-manager/MMRenamePanel.vue'
import { usualNames } from '@/views/__tests__/usualNames'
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

describe('the season of the folder a file is in', () => {
  it.each([
    ['/media/Test Show (2005)/Saison 03 (MULTI)/Episode 1.mkv', 3],
    ['/media/Test Show/Season 10/a.mkv', 10],
    ['/media/Test Show/S02/a.mkv', 2],
    ['/media/Test Show (2005)/a.mkv', null],
    ['/media/24/a.mkv', null],
    ['a.mkv', null],
    [undefined, null],
  ])('%s', (path, season) => {
    expect(seasonOfFolder(path)).toBe(season)
  })
})

describe('the title left of a name', () => {
  it.each([
    ['Saison 01 (MULTI)', ''],
    ['Season 2', ''],
    ['Staffel 3', ''],
    ['Épisode 10 Title.mkv', ''],
    ['Test Show Ep 07.mkv', 'Test Show'],
    ['Test Show S01E02 Title.mkv', 'Test Show'],
    ['Test Show Season 2 1080p', 'Test Show'],
    // "ep" inside a word, or a season that is part of the title.
    ['Independent Test (1996).mkv', 'Independent Test'],
    ['Deep Test.mkv', 'Deep Test'],
    ['The Test Season (2006).mkv', 'The Test Season'],
  ])('%s', (name, title) => {
    expect(cleanName(name)).toBe(title)
  })
})

describe('the file each name is for', () => {
  const files = (...paths) => paths.map(path => ({ name: path.split('/').at(-1), path }))
  const given = (names, ...paths) => filesFor(names, files(...paths)).map(f => f?.path)

  it('the one that bears its numbers, its season told by its folder', () => {
    expect(
      given(
        ['Show - S01E01 - A.mkv', 'Show - S01E02 - B.mkv', 'Show - S02E01 - C.mkv'],
        '/Season 1/Episode 1.mkv',
        '/Season 1/Episode 14.mkv',
        '/Season 2/Episode 1.mkv',
      ),
    ).toEqual(['/Season 1/Episode 1.mkv', undefined, '/Season 2/Episode 1.mkv'])
  })

  it('once some are sure, only a file that says nothing is given by its place', () => {
    expect(
      given(
        ['Show - S01E01.mkv', 'Show - S01E02.mkv'],
        '/a/Episode 9.mkv',
        '/a/Episode 1.mkv',
        '/a/Alpha.mkv',
      ),
    ).toEqual(['/a/Episode 1.mkv', '/a/Alpha.mkv'])
  })

  it('down the list when no number helps: numbered since the first season, or not at all', () => {
    expect(
      given(['Show - S02E01.mkv', 'Show - S02E02.mkv'], '/a/Episode 27.mkv', '/a/Episode 28.mkv'),
    ).toEqual(['/a/Episode 27.mkv', '/a/Episode 28.mkv'])
    expect(given(['One.mkv', 'Two.mkv'], '/a/Alpha.mkv')).toEqual(['/a/Alpha.mkv', undefined])
  })

  it('never one of another season', () => {
    expect(
      given(
        ['Show - S01E01.mkv', 'Show - S02E01.mkv', 'Show - S02E02.mkv'],
        '/Season 2/Alpha.mkv',
        '/Season 2/Beta.mkv',
        '/Season 1/Gamma.mkv',
      ),
    ).toEqual(['/Season 1/Gamma.mkv', '/Season 2/Alpha.mkv', '/Season 2/Beta.mkv'])
  })

  it('the next one too for a name typed without its numbers', () => {
    expect(
      given(['Show - S02E01.mkv', 'Bonus.mkv'], '/Season 2/Alpha.mkv', '/Season 2/Beta.mkv'),
    ).toEqual(['/Season 2/Alpha.mkv', '/Season 2/Beta.mkv'])
  })

  it('leaves two files of one episode apart', () => {
    expect(
      given(['Show - S01E01.mkv', 'Show - S01E02.mkv'], '/a/Episode 1.mkv', '/b/Episode 1.mkv'),
    ).toEqual(['/a/Episode 1.mkv', undefined])
  })
})

describe('naming a season', () => {
  const file = name => ({ name, path: `/media/series/${name}`, type: 'file' })
  // The names are written by the server; the rest of what is asked is for TMDB.
  const tmdb = answer =>
    fetch.mockImplementation(async (url, options) =>
      String(url).endsWith('/naming/write')
        ? new Response(JSON.stringify(usualNames(JSON.parse(options.body))))
        : answer(url),
    )

  beforeEach(() => {
    const episodes = Array.from({ length: 130 }, (_, n) => ({
      number: n + 1,
      name: `Title ${n + 1}`,
    }))
    vi.stubGlobal('fetch', vi.fn())
    tmdb(
      async url => new Response(JSON.stringify(/\/season\/1\b/.test(String(url)) ? episodes : [])),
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
      ['Test Show - S01E400 - Episode 400.mkv', true],
    ])
  })

  it.each([
    ['fr-FR', 'Épisode'],
    ['de-DE', 'Folge'],
    ['en-US', 'Episode'],
  ])(
    'keeps the number of an episode TMDB skips, as the end of a double one: %s',
    async (lang, word) => {
      state.namingSettings.value = { language: lang }
      const without3 = [1, 2, 4, 5].map(number => ({ number, name: `Title ${number}` }))
      tmdb(async () => new Response(JSON.stringify(without3)))

      // One episode of the season has no file: its name must not go to the one left over.
      await named('Show.S01E01.mkv', 'Show.S01E02.mkv', 'Show.S01E03.mkv', 'Show.S01E04.mkv')
      state.namingSettings.value = null

      expect(state.newNames.value.map(one => [one.name, one.isUnknown])).toEqual([
        ['Test Show - S01E01 - Title 1.mkv', false],
        ['Test Show - S01E02 - Title 2.mkv', false],
        [`Test Show - S01E03 - ${word} 3.mkv`, true],
        ['Test Show - S01E04 - Title 4.mkv', false],
      ])
    },
  )

  it.each([
    ['does not answer', async () => Promise.reject(new TypeError('Failed to fetch'))],
    ['answers an error', async () => new Response(JSON.stringify({ error: 'tmdb_down' }))],
    ['has no episode yet', async () => new Response('[]')],
  ])('says of no episode that TMDB lacks it when TMDB %s', async (_why, answer) => {
    tmdb(answer)

    expect(await named('Show.S01E01.mkv', 'Show.S01E02.mkv')).toEqual([
      ['Test Show - S01E01 - Episode 1.mkv', true],
      ['Test Show - S01E02 - Episode 2.mkv', true],
    ])
    expect(state.newNames.value.some(one => one.isUnknown)).toBe(false)
  })

  it('guesses in order when no number helps: numbered since the first season', async () => {
    const two = [1, 2].map(number => ({ number, name: `Title ${number}` }))
    tmdb(async () => new Response(JSON.stringify(two)))

    expect(await named('Episode 27.mkv', 'Episode 28.mkv')).toEqual([
      ['Test Show - S01E01 - Title 1.mkv', true],
      ['Test Show - S01E02 - Title 2.mkv', true],
    ])
  })

  it('takes the title of each file from its own season', async () => {
    tmdb(async url => {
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

  describe('several seasons at once', () => {
    const inFolder = (season, name) => ({
      name,
      path: `/media/series/Test Show (2005)/Saison 0${season} (MULTI)/${name}`,
      type: 'file',
    })
    const LIST = [
      inFolder(1, 'Épisode 1 A.mkv'),
      inFolder(1, 'Épisode 10 B.mkv'),
      inFolder(1, 'Épisode 2 C.mkv'),
      inFolder(2, 'Épisode 1 D.mkv'),
      inFolder(2, '03 - E.mkv'),
      inFolder(2, '04 - F.mkv'),
    ]
    const EPISODES = Array.from({ length: 10 }, (_, n) => ({ number: n + 1, name: `T${n + 1}` }))

    beforeEach(() => {
      tmdb(async url => {
        const one = /\/season\/\d/.test(String(url))
        return new Response(JSON.stringify(one ? EPISODES : [{ number: 1 }, { number: 2 }]))
      })
      state.filtered.value = LIST
      state.checked.value = new Set(LIST.keys())
    })

    it.each([null, 1])(
      'takes the season from the folder of each file (panel: %s)',
      async season => {
        state.currentSeason.value = season
        await doMatch()
        expect(state.newNames.value.map(one => [one.name, one.mismatch])).toEqual([
          ['Test Show - S01E01 - T1.mkv', false],
          ['Test Show - S01E10 - T10.mkv', false],
          ['Test Show - S01E02 - T2.mkv', false],
          ['Test Show - S02E01 - T1.mkv', false],
          ['Test Show - S02E03 - T3.mkv', false],
          ['Test Show - S02E04 - T4.mkv', false],
        ])
      },
    )

    it('follows the season chosen for the files of a single folder', async () => {
      state.filtered.value = LIST.slice(0, 3)
      state.checked.value = new Set([0])
      state.currentSeason.value = 2
      await doMatch()
      expect(state.newNames.value.map(one => one.name)).toEqual(['Test Show - S02E01 - T1.mkv'])
    })

    it('gives the names of every season added to the files that bear their numbers', async () => {
      await doMatch(true)
      expect(
        pairedNames()
          .filter(one => one.path)
          .map(one => [one.oldName, one.name]),
      ).toEqual([
        ['Épisode 1 A.mkv', 'Test Show - S01E01 - T1.mkv'],
        ['Épisode 2 C.mkv', 'Test Show - S01E02 - T2.mkv'],
        ['Épisode 10 B.mkv', 'Test Show - S01E10 - T10.mkv'],
        ['Épisode 1 D.mkv', 'Test Show - S02E01 - T1.mkv'],
        ['03 - E.mkv', 'Test Show - S02E03 - T3.mkv'],
        ['04 - F.mkv', 'Test Show - S02E04 - T4.mkv'],
      ])
    })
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

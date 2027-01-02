/** The configuration of the page changes the names it gives: the settings are those of the new version too. */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import * as state from '@/composables/mediaManagerState'
import { doMatch } from '@/composables/mediaManagerMatch'
import { pairedNames } from '@/composables/mediaManagerRename'
import fr from '@/locales/fr.json'
import { click, file, messages, mountMediaManager } from './mediaManagerPage'
import { NAMING, usualNames } from './usualNames'

const SHOW = { id: 1, title: 'Test Show', year: '2005', type: 'tv', original: 'Test Show' }
const EPISODES = [1, 2].map(number => ({
  number,
  name: `Part ${number}`,
  date: `2005-03-0${number}`,
}))

let answers
let page
let asked

beforeEach(async () => {
  vi.spyOn(console, 'error').mockImplementation(() => {})
  asked = []
  answers = {
    'files/dl': [file('Show.S01E01.VOSTFR.mkv', '/media/dl'), file('Show.S01E02.mkv', '/media/dl')],
    'tmdb/tv/1/season/1?language=fr-FR': EPISODES,
    'naming/write': body => {
      asked.push(...body.files)
      return usualNames(body)
    },
  }
  page = await mountMediaManager(answers)
})
afterEach(() => {
  page.unmount()
  vi.restoreAllMocks()
})

const names = () => state.newNames.value.map(one => one.name)
const opened = name => document.querySelector(`.fm-mw-input[aria-label="${name}"]`)
const configure = () => click('.mm-btn-config')

async function nameSeason(addMode) {
  state.searchType.value = 'tv'
  state.selectedTmdb.value = SHOW
  state.currentSeason.value = 1
  await flushPromises()
  await doMatch(addMode)
}

describe('MediaManagerView — how files are named', () => {
  it('says that no name could be made when the server does not answer', async () => {
    answers['naming/write'] = () => Promise.reject(new TypeError('Failed to fetch'))
    state.checked.value = new Set([0, 1])
    await expect(nameSeason()).rejects.toThrow()
    expect(names()).toEqual([])
    expect(messages()).toHaveLength(1)
  })

  it('asks the server for the names, with all it knows of each file', async () => {
    state.checked.value = new Set([0, 1])
    await nameSeason()

    expect(names()).toEqual(['Test Show - S01E01 - Part 1.mkv', 'Test Show - S01E02 - Part 2.mkv'])
    expect(asked[0]).toEqual({
      is_series: true,
      title: 'Test Show',
      year: 2005,
      season: 1,
      episode: 1,
      name: 'Part 1',
      date: '2005-03-01',
      current: 'Show.S01E01.VOSTFR.mkv',
    })
  })

  it('gives to its file a name that shows no number', async () => {
    answers['naming/write'] = ({ files }) => ({ names: files.map(one => `${one.date}.mkv`) })
    state.files.value = state.filtered.value = [...state.filtered.value].reverse()
    await nameSeason(true)

    expect(pairedNames().map(one => [one.oldName, one.name])).toEqual([
      ['Show.S01E01.VOSTFR.mkv', '2005-03-01.mkv'],
      ['Show.S01E02.mkv', '2005-03-02.mkv'],
    ])
  })

  it('says it when the replacements leave nothing of a name', async () => {
    answers['naming/write'] = { names: [null, 'Test Show - S01E02.mkv'] }
    state.checked.value = new Set([0, 1])
    await nameSeason()

    expect(names()).toEqual(['Test Show - S01E02.mkv'])
    expect(messages()).toEqual([fr.fileManager.whyLong.nothing_left])
  })

  it('saves the models and the replacements for everyone', async () => {
    const saved = []
    answers.naming = body => {
      if (body) saved.push(body)
      return body ? body.settings : NAMING
    }
    await configure()
    const input = opened(fr.fileManager.model.movie)
    input.value = '{année} {titre}'
    input.dispatchEvent(new Event('input'))
    await click('.mm-config-footer button')

    expect(saved).toEqual([{ settings: { ...NAMING, movie: '{year} {title}' }, replaces: NAMING }])
    expect(messages()).toEqual([fr.mediaManager.namingSaved])
    expect(state.namingSettings.value.movie).toBe('{year} {title}')
  })

  it('keeps what was typed when the server refuses it', async () => {
    await configure()
    const input = opened(fr.fileManager.model.movie)
    input.value = '{année}'
    input.dispatchEvent(new Event('input'))
    answers.naming = () => Promise.reject(new Error('naming_model_without_title'))
    await click('.mm-config-footer button')

    expect(opened(fr.fileManager.model.movie).value).toBe('{année}')
    expect(state.namingSettings.value).toEqual(NAMING)
    expect(messages()).toHaveLength(1)
  })

  it('looks titles up in the language saved for everyone', async () => {
    const saved = []
    answers.naming = body => {
      saved.push(body.settings.language)
      return body.settings
    }
    await configure()
    await click([...document.querySelectorAll('.mm-config-tab')].at(2))
    document.querySelector('.mm-lang-stack input[value="de-DE"]').dispatchEvent(new Event('change'))
    await flushPromises()
    await click('.mm-config-footer button')

    expect(saved).toEqual(['de-DE'])
    expect(state.titleLang.value).toBe('de-DE')
  })
})

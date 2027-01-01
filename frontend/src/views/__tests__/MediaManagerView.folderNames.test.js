/**
 * "Organize folders" proposes no name that loses its series, and sends none
 * that another folder has.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import i18n from '@/i18n'
import fr from '@/locales/fr.json'
import * as state from '@/composables/mediaManagerState'
import { setCat, toggleMultiCat } from '@/composables/mediaManagerNavigation'
import { execRenameAllFolders, openFolderModal } from '@/composables/mediaManagerFolderModal'
import { click, enter, folder, hold, messages, mountMediaManager } from './mediaManagerPage'

const TEXTS = fr.mediaManager

let answers
let page

beforeEach(async () => {
  vi.spyOn(console, 'error').mockImplementation(() => {})
  answers = {
    'files/dl': [folder('Show.A.S01', '/media/dl'), folder('Show.B.S01', '/media/dl')],
    'files/series': [folder('Test Show', '/media/series')],
    rename: ({ old_path, new_name }) => ({
      success: true,
      new_path: old_path.replace(/[^/]+$/, new_name),
    }),
  }
  page = await mountMediaManager(answers)
})
afterEach(() => {
  delete state.anomalyRules.value._tmdbLang
  state.modalFolders.value.show = false
  page.unmount()
  vi.restoreAllMocks()
})

const inputs = () => [...document.querySelectorAll('.mf-folder-input')]
const proposed = () => inputs().map(input => input.value)
const flagged = () =>
  inputs().flatMap((input, i) => (input.getAttribute('aria-invalid') === 'true' ? [i] : []))
const renameAll = () => document.querySelector('.mf-btn-accent')
const renamed = () => page.asked.map(([route, body]) => [route, body.old_path, body.new_name])

async function type(i, value) {
  inputs()[i].value = value
  inputs()[i].dispatchEvent(new Event('input'))
  await flushPromises()
}
// Opens "Test Show", which holds these folders, then "Organize folders".
async function organize(...names) {
  answers['files/series?subpath=Test Show'] = names.map(n => folder(n, '/media/series/Test Show'))
  setCat('series')
  await flushPromises()
  await enter('Test Show')
  state.selectedTmdb.value = { id: 1, title: 'Test Show', year: '', type: 'tv' }
  openFolderModal()
  await flushPromises()
}

describe('MediaManagerView — "Organize folders"', () => {
  it.each([
    ['a tab', () => {}],
    ['"All"', toggleMultiCat],
  ])('keeps the names at the root of %s, where each folder is another series', async (_n, go) => {
    go()
    state.selectedTmdb.value = null
    await flushPromises()
    state.selectedTmdb.value = { id: 1, title: 'Show A', year: '2020', type: 'tv' }

    openFolderModal()
    await flushPromises()

    expect(proposed()).toEqual(state.files.value.map(f => f.name))
    expect(renameAll().disabled).toBe(true)
  })

  it.each([
    ['of the open series', ['Test.Show.S01.MULTi', 'Test Show (2020) - Saison 2', '3']],
    ['of the open series, in another language', ['Autre.Titre.S01', 'Autre Titre s02', 'S03']],
  ])('proposes the season for the folders %s', async (_name, names) => {
    await organize(...names)

    expect(proposed()).toEqual(['Saison 01', 'Saison 02', 'Saison 03'])
  })

  it.each([
    ['fr-FR', 'Saison 01'],
    ['en-US', 'Season 01'],
    ['de-DE', 'Staffel 01'],
    ['es-ES', 'Temporada 01'],
  ])('names a season in the language of the titles, %s', async (language, name) => {
    state.anomalyRules.value = { ...state.anomalyRules.value, _tmdbLang: language }
    await organize('Staffel 1')

    expect(proposed()).toEqual([name])
  })

  it('looks titles up in the language of the interface until one is chosen', () => {
    expect(state.titleLang.value).toBe('fr-FR')
    i18n.global.locale.value = 'en'
    expect(state.titleLang.value).toBe('en-US')
    state.anomalyRules.value = { ...state.anomalyRules.value, _tmdbLang: 'it-IT' }
    expect(state.titleLang.value).toBe('it-IT')
  })

  it('keeps the title of each folder when they are not of one series', async () => {
    const names = ['Show.A.S01.MULTi', 'Show.B.S02.FRENCH', 'Test Show S03']
    await organize(...names)

    expect(proposed()).toEqual(['Show.A.S01.MULTi', 'Show.B.S02.FRENCH', 'Saison 03'])
  })

  it('keeps every name while the series is not known, and says so on request', async () => {
    await organize('Show S01', '24')
    state.selectedTmdb.value = null

    await click('.mf-btn-secondary')

    expect(proposed()).toEqual(['Show S01', '24'])
    expect(messages()).toEqual([TEXTS.autoDetectNeedsSeries])
  })

  it('renames, from "All", the folder of its own tab', async () => {
    answers['files/dl'] = [folder('Test Show', '/media/dl')]
    toggleMultiCat()
    await flushPromises()
    state.selectedTmdb.value = { id: 1, title: 'Show A', year: '2020', type: 'tv' }
    openFolderModal()
    await flushPromises()
    const i = state.folderExistingDirs.value.findIndex(d => d.path === '/media/series/Test Show')

    await type(i, 'New Show')
    await click(renameAll())

    expect(renamed()).toEqual([['rename', '/media/series/Test Show', 'New Show']])
  })

  it('proposes the seasons inside a series, and renames each folder by its path', async () => {
    await organize('Show S01', 'Show S02')
    expect(proposed()).toEqual(['Saison 01', 'Saison 02'])

    await click(renameAll())

    expect(renamed()).toEqual([
      ['rename', '/media/series/Test Show/Show S01', 'Saison 01'],
      ['rename', '/media/series/Test Show/Show S02', 'Saison 02'],
    ])
  })

  it('sends nothing while two folders would have the same name', async () => {
    await organize('Show S01 VF', 'Show S01 VO', 'Show S02')

    expect(flagged()).toEqual([0, 1])
    expect(document.querySelector('.mf-clash').textContent.trim()).toBe(TEXTS.folderNamesClash)
    expect(renameAll().disabled).toBe(true)

    await type(1, 'Saison 01 VO')

    expect(flagged()).toEqual([])
    expect(renameAll().disabled).toBe(false)
  })

  it.each([
    ['that another folder keeps', ['Saison 01', 'Show S02'], 1, 'Saison 01', [1]],
    ['told apart by a capital only', ['Saison 01', 'Show S02'], 1, 'saison 01', [1]],
    ['the server would clean up', ['Saison 01', 'Show S02'], 1, ' Saison  01, ', [1]],
    ['with another kind of space', ['Saison 01', 'Show S02'], 1, 'Saison\u00a001', [1]],
    ['written with another accent', ['Série', 'Show S02'], 1, 'Se\u0301rie', [1]],
    ['that another folder is about to leave', ['Saison 1', 'Saison 2'], 0, 'Saison 2', [0]],
  ])('refuses a name %s', async (_name, names, i, value, expected) => {
    await organize(...names)

    await type(i, value)

    expect(flagged()).toEqual(expected)
    expect(renameAll().disabled).toBe(true)
  })

  it('lets a folder change its own capitals', async () => {
    await organize('saison 01', 'Saison 02')

    expect(proposed()).toEqual(['Saison 01', 'Saison 02'])
    expect(flagged()).toEqual([])
  })

  it('tries again on the same folder after a refusal, and says why', async () => {
    const accept = answers.rename
    answers.rename = { error: 'destination_exists' }
    await organize('Show S01')
    await click(renameAll())
    expect(messages()).toContain(TEXTS.errors.destination_exists)

    answers.rename = accept
    await type(0, 'Saison 1 bis')
    await click(renameAll())

    expect(renamed().at(-1)).toEqual(['rename', '/media/series/Test Show/Show S01', 'Saison 1 bis'])
  })

  it('sends nothing either when it is asked without the button', async () => {
    await organize('Show S01 VF', 'Show S01 VO')

    await execRenameAllFolders()

    expect(page.asked).toEqual([])
    expect(messages()).toEqual([TEXTS.folderNamesClash])
  })

  it('sends each name once, though the button is pressed twice', async () => {
    const release = hold(answers, 'rename', answers.rename)
    await organize('Show S01', 'Show S02')
    renameAll().click()
    renameAll().click()

    await release()

    expect(renamed()).toHaveLength(2)
  })

  it('sends the names that were checked, not one edited meanwhile', async () => {
    const release = hold(answers, 'rename', answers.rename)
    await organize('Show S01', 'Show S02')
    await click(renameAll())

    await type(1, 'Saison 01')
    await release()

    expect(renamed().map(([, , name]) => name)).toEqual(['Saison 01', 'Saison 02'])
  })
})

it('creates the seasons in the series that was open, though another tab is by now', async () => {
  await organize('Show S01')
  state.folderSeriesName.value = 'New Show'
  state.folderSeasonTags.value = [{ season: 2, active: true }]
  const release = hold(answers, 'rename-folder', {
    success: true,
    new_path: '/media/series/New Show',
  })
  await click(document.querySelector('.mf-btn-primary'))

  setCat('dl')
  await release()

  expect(page.asked.at(-1)).toEqual([
    'create-folders',
    { folders: [{ parent_path: '/media/series/New Show', folder_name: 'Saison 02' }] },
  ])
  expect(state.subPath.value).toBe('')
})

describe('MediaManagerView — the seasons of a new folder', () => {
  const organizeNew = async () => {
    state.selectedTmdb.value = { id: 1, title: 'New Show', year: '', type: 'tv' }
    openFolderModal()
    state.folderSeasonTags.value = [{ season: 1, active: true }]
    await flushPromises()
  }

  it('go where the window says, from "All" too', async () => {
    setCat('series')
    toggleMultiCat()
    await flushPromises()
    await organizeNew()
    expect(document.querySelector('.mf-header').textContent).toContain('Series')
    answers['create-folders'] = { results: [{ success: true }] }

    await click('.mf-btn-primary')

    expect(page.asked).toEqual([
      [
        'create-folders',
        { folders: [{ parent_path: '/media/series/New Show', folder_name: 'Saison 01' }] },
      ],
    ])
    expect(messages()).toEqual([TEXTS.seasonsCreated.replace('{count}', 1)])
  })

  it.each([
    [
      'refused',
      { results: [{ error: 'create_folder_failed' }] },
      TEXTS.errors.create_folder_failed,
    ],
    [
      'left without an answer',
      () => {
        throw new Error('http_504')
      },
      TEXTS.errors.no_answer,
    ],
  ])('are not announced when they were %s', async (_name, answer, message) => {
    answers['create-folders'] = answer
    await organizeNew()

    await click('.mf-btn-primary')

    expect(messages()).toEqual([message])
  })
})

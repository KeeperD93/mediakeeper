/**
 * Two folders become one only once the user has agreed to it: whichever way a
 * folder is renamed, the server refuses first, and the page asks.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import fr from '@/locales/fr.json'
import * as state from '@/composables/mediaManagerState'
import { setCat } from '@/composables/mediaManagerNavigation'
import { openFolderModal } from '@/composables/mediaManagerFolderModal'
import { openRenameFolderModal } from '@/composables/mediaManagerRenameFolder'
import {
  click,
  enter,
  fire,
  folder,
  messages,
  mountMediaManager,
  row,
  text,
} from './mediaManagerPage'

const TEXTS = fr.mediaManager
const HOME = '/media/series/Test Show'

let answers
let page
let linkedTo

// A server that holds "Saison 01" next to the folder being renamed.
const server = source => body => {
  const existing = `${source.replace(/[^/]+$/, '')}Saison 01`
  if (body.merge) return { success: true, merged: true, new_path: existing }
  return {
    error: 'merge_not_agreed',
    source_path: source,
    existing_path: existing,
    filled_path: linkedTo ?? existing,
  }
}

beforeEach(async () => {
  linkedTo = null
  vi.spyOn(console, 'error').mockImplementation(() => {})
  answers = {
    'files/series': [folder('Test Show', '/media/series')],
    'files/series?subpath=Test Show': [folder('Show S01', HOME)],
    'files/series?subpath=Saison 01': [],
    'folder-contents': vi.fn(() => ({ files: 20, hidden: 0, complete: true })),
    rename: server(`${HOME}/Show S01`),
    'rename-folder': server(HOME),
  }
  page = await mountMediaManager(answers)
  setCat('series')
  await flushPromises()
  await enter('Test Show')
})
afterEach(() => {
  state.modalFolders.value.show = false
  page.unmount()
  vi.restoreAllMocks()
})

const inFolder = {
  source: `${HOME}/Show S01`,
  request: ['rename', { old_path: `${HOME}/Show S01` }],
}
const openFolder = {
  source: HOME,
  request: ['rename-folder', { cat: 'series', subpath: 'Test Show' }],
}
const WAYS = [
  [
    'the right-click menu',
    inFolder,
    async () => {
      await fire(row('Show S01'), 'contextmenu')
      await click('.mm-ctx-item')
      const input = document.querySelector('.mm-inline-rename-body input')
      input.value = 'Saison 01'
      input.dispatchEvent(new Event('input'))
      await flushPromises()
      await click('.mm-ctx-rename-modal .mm-btn-accent')
    },
  ],
  [
    '"Rename folder"',
    openFolder,
    async () => {
      openRenameFolderModal()
      state.renameFolderValue.value = 'Saison 01'
      await flushPromises()
      await click('.mr-btn-primary')
    },
  ],
  [
    'the main button of "Organize folders"',
    openFolder,
    async () => {
      openFolderModal()
      state.folderSeriesName.value = 'Saison 01'
      await flushPromises()
      await click('.mf-btn-primary')
    },
  ],
  [
    '"Rename all"',
    inFolder,
    async () => {
      openFolderModal()
      state.folderExistingDirs.value[0].newName = 'Saison 01'
      await flushPromises()
      await click('.mf-btn-accent')
    },
  ],
]

describe.each(WAYS)('MediaManagerView — a name already taken, from %s', (_n, way, rename) => {
  const sent = merge => [way.request[0], { ...way.request[1], new_name: 'Saison 01', ...merge }]

  it('asks, naming the two folders and what they hold together', async () => {
    await rename()

    const named = name => TEXTS.folderNamed.replace('{name}', name)
    const source = way.source.split('/').pop()
    expect(page.question()).toEqual({
      message: TEXTS.mergeQuestion.replace('{name}', 'Saison 01'),
      items: [named(source), named('Saison 01')],
      detail: text('folderContents', 2, { count: 20 }),
      acceptable: true,
    })
    expect(answers['folder-contents']).toHaveBeenCalledWith({
      paths: [way.source, way.source.replace(/[^/]+$/, 'Saison 01')],
    })
    expect(page.asked).toEqual([sent()])
  })

  it('names and counts the folder that a shortcut of that name opens', async () => {
    linkedTo = '/media/dl/Original'

    await rename()

    expect(page.question().items[1]).toBe(TEXTS.folderNamed.replace('{name}', 'Original'))
    expect(answers['folder-contents']).toHaveBeenCalledWith({ paths: [way.source, linkedTo] })
  })

  it('leaves both as they are on "no"', async () => {
    await rename()

    await click('.mk-confirm-btn-cancel')

    expect(page.asked).toEqual([sent()])
    expect(state.subPath.value).toBe('Test Show')
    expect(messages().filter(m => /erreur|échou|abouti/.test(m))).toEqual([])
  })

  it('reads the folder again when the merge stopped half way', async () => {
    const route = way.request[0]
    const refuse = answers[route]
    answers[route] = body => (body.merge ? { error: 'merge_kept_same_names' } : refuse(body))
    await rename()
    const list = vi.fn(() => [])
    answers['files/series?subpath=Test Show'] = list

    await click('.mk-confirm-btn-confirm')

    expect(messages()).toContain(TEXTS.errors.merge_kept_same_names)
    expect(list).toHaveBeenCalled()
  })

  it('joins them on "yes", and says so', async () => {
    await rename()

    await click('.mk-confirm-btn-confirm')

    expect(page.asked).toEqual([sent(), sent({ merge: true })])
    expect(messages()).toContain(TEXTS.folderMerged.replace('{name}', 'Saison 01'))
  })
})

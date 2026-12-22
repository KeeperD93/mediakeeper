/**
 * A refusal may come after the disk has changed: a copy kept at the destination,
 * an original that stayed. Whatever was asked, its reason is said and the list is
 * read again.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import fr from '@/locales/fr.json'
import * as state from '@/composables/mediaManagerState'
import { openFolderModal } from '@/composables/mediaManagerFolderModal'
import { undoMove } from '@/composables/mediaManagerMoveModal'
import { undoRename } from '@/composables/mediaManagerRename'
import { openRenameFolderModal } from '@/composables/mediaManagerRenameFolder'
import {
  click,
  enter,
  file,
  fire,
  folder,
  messages,
  mountMediaManager,
  row,
  tick,
} from './mediaManagerPage'

const TEXTS = fr.mediaManager.errors
const HERE = '/media/dl/Show'

let answers
let list
let page

beforeEach(async () => {
  vi.spyOn(console, 'error').mockImplementation(() => {})
  state.moveHistory.value = []
  state.renameHistory.value = []
  list = vi.fn(() => [folder('S01', HERE), file('E01.mkv', HERE)])
  answers = {
    'files/dl': [folder('Show', '/media/dl')],
    'files/dl?subpath=Show': list,
    'files/dl?subpath=Show/S01': [file('E02.mkv', `${HERE}/S01`)],
  }
  page = await mountMediaManager(answers)
  await enter('Show')
})
afterEach(() => {
  state.modalFolders.value.show = false
  state.showRenameErrorsModal.value = false
  page.unmount()
  vi.restoreAllMocks()
})

function refuse(code) {
  const refusal = { error: code }
  Object.assign(answers, {
    move: refusal,
    'move-overwrite': refusal,
    rename: refusal,
    'rename-folder': refusal,
    'rename-batch': ({ items }) => items.map(() => refusal),
    'delete-batch': ({ paths }) => ({ results: paths.map(path => ({ path, ...refusal })) }),
  })
  list.mockClear()
}
const said = code =>
  messages().some(m => m.includes(TEXTS[code])) || document.body.textContent.includes(TEXTS[code])

const accept = () => click('.mk-confirm-btn-confirm')
const dropOnTab = async () => {
  await fire(row('E01.mkv'), 'dragstart')
  await fire(document.querySelectorAll('.mm-tab')[1], 'drop')
}
const past = { name: 'E01.mkv', oldName: 'a.mkv', newName: 'E01.mkv', path: `${HERE}/a.mkv` }

const WAYS = [
  ['a move', dropOnTab],
  [
    'a replacement',
    async () => {
      answers['check-move-conflicts'] = { conflicts: [{ name: 'E01.mkv' }] }
      await dropOnTab()
      await click('.mm-overlay.show .mm-btn-warn-light')
    },
  ],
  [
    'an extraction',
    async () => {
      await tick('S01')
      await click('.mm-toolbar [title^="Extraire les fichiers"]')
    },
  ],
  [
    'a deletion',
    async () => {
      await click(row('E01.mkv').querySelector('.mm-row-del'))
      await accept()
    },
  ],
  [
    'a rename by the right-click menu',
    async () => {
      await fire(row('E01.mkv'), 'contextmenu')
      await click('.mm-ctx-item')
      const input = document.querySelector('.mm-inline-rename-body input')
      input.value = 'New.mkv'
      input.dispatchEvent(new Event('input'))
      await flushPromises()
      await click('.mm-ctx-rename-modal .mm-btn-accent')
    },
  ],
  [
    'the names proposed',
    async () => {
      state.newNames.value = [
        { name: 'New.mkv', ext: 'mkv', path: `${HERE}/E01.mkv`, oldName: 'E01.mkv' },
      ]
      await flushPromises()
      await click('.mm-center-actions .mm-btn-success')
      await click('.mm-overlay.show .mm-btn-success')
    },
  ],
  [
    'a rename of the open folder',
    async () => {
      openRenameFolderModal()
      state.renameFolderValue.value = 'New Show'
      await flushPromises()
      await click('.mr-btn-primary')
    },
  ],
  [
    'the main button of "Organize folders"',
    async () => {
      openFolderModal()
      state.folderSeriesName.value = 'New Show'
      await flushPromises()
      await click('.mf-btn-primary')
    },
  ],
  [
    '"Rename all" of "Organize folders"',
    async () => {
      openFolderModal()
      state.folderExistingDirs.value[0].newName = 'Saison 01'
      await flushPromises()
      await click('.mf-btn-accent')
    },
  ],
  [
    'a move undone',
    async () => {
      const items = [{ ...past, oldPath: '/media/movies/E01.mkv', newPath: `${HERE}/E01.mkv` }]
      state.moveHistory.value = [{ timestamp: 1, items, dest: HERE }]
      undoMove(0)
      await flushPromises()
      await accept()
    },
  ],
  [
    'a rename undone',
    async () => {
      state.renameHistory.value = [{ timestamp: 1, cat: 'dl', items: [past] }]
      undoRename(0)
      await flushPromises()
      await accept()
    },
  ],
]

describe('MediaManagerView — the original stayed beside its copy', () => {
  it.each(WAYS)('%s says it and reads the list again', async (_name, act) => {
    refuse('source_kept')

    await act()

    expect(said('source_kept')).toBe(true)
    expect(list).toHaveBeenCalled()
  })
})

describe('MediaManagerView — each reason a move stops for', () => {
  it.each([
    'link_over_file',
    'source_changed',
    'copy_set_aside',
    'target_changed',
    'item_busy',
    'copy_mismatch',
  ])('%s has its own words', async code => {
    refuse(code)

    await dropOnTab()

    expect(messages()).toEqual([expect.stringContaining(TEXTS[code])])
    expect(list).toHaveBeenCalled()
  })
})

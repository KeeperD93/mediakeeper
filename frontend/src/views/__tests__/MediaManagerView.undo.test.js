/**
 * An action undone later tells the server which file it was about, by what the
 * server said of it then, and one that another file replaced since is said to
 * have stayed.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import fr from '@/locales/fr.json'
import * as state from '@/composables/mediaManagerState'
import { undoMove } from '@/composables/mediaManagerMoveModal'
import { undoRename } from '@/composables/mediaManagerRename'
import {
  click,
  enter,
  file,
  fire,
  folder,
  messages,
  mountMediaManager,
  row,
} from './mediaManagerPage'

// As the list shows them while they are being downloaded, then as they end up.
const LISTED = { size: 300, mtime: 1700000000 }
const DONE = { size: 700, mtime: 1700009000.25 }
const EPISODE = { ...file('E01.mkv', '/media/dl/Pack/S01'), ...LISTED }

let answers
let page

beforeEach(async () => {
  vi.spyOn(console, 'error').mockImplementation(() => {})
  state.moveHistory.value = []
  state.renameHistory.value = []
  answers = {
    'files/dl': [folder('Pack', '/media/dl'), { ...file('A.mkv', '/media/dl'), ...LISTED }],
    'files/dl?subpath=Pack': [folder('S01', '/media/dl/Pack')],
    'files/dl?subpath=Pack/S01': [EPISODE],
    move: ({ src_path }) => ({ success: true, state: src_path.endsWith('.mkv') ? DONE : null }),
    'rename-batch': ({ items }) =>
      items.map(i => ({ success: true, new_path: `/${i.new_name}`, state: DONE })),
  }
  page = await mountMediaManager(answers)
})
afterEach(() => {
  page.unmount()
  vi.restoreAllMocks()
})

const drop = async name => {
  await fire(row(name), 'dragstart')
  await fire(document.querySelectorAll('.mm-tab')[1], 'drop')
}
async function undo(what) {
  page.asked.length = 0
  what(0)
  await flushPromises()
  await click('.mk-confirm-btn-confirm')
}

describe('MediaManagerView — undoing', () => {
  it('a move names the file by its size and date', async () => {
    await drop('A.mkv')

    await undo(undoMove)

    expect(page.asked).toEqual([
      ['move', { src_path: '/media/movies/A.mkv', dest_folder: '/media/dl', expected: DONE }],
    ])
  })

  it('an extraction does too', async () => {
    await enter('Pack')
    state.checked.value = new Set([0])
    await flushPromises()
    await click([...document.querySelectorAll('.mm-toolbar .mm-btn-accent')].at(-1))

    await undo(undoMove)

    expect(page.asked[0][1].expected).toEqual(DONE)
  })

  it('a rename does too', async () => {
    state.newNames.value = [
      { name: 'B.mkv', ext: 'mkv', path: '/media/dl/A.mkv', oldName: 'A.mkv' },
    ]
    await flushPromises()
    await click('.mm-center-actions .mm-btn-success')
    await click('.mm-overlay.show .mm-btn-success')

    await undo(undoRename)

    expect(page.asked).toEqual([
      [
        'rename-batch',
        { items: [{ old_path: '/B.mkv', new_name: 'A.mkv', expected: DONE }], cat: 'dl' },
      ],
    ])
  })

  it('the move of a folder has no size nor date to go by', async () => {
    await drop('Pack')

    await undo(undoMove)

    expect(page.asked).toEqual([
      ['move', { src_path: '/media/movies/Pack', dest_folder: '/media/dl', expected: null }],
    ])
  })

  it.each([
    ['a move', undoMove, 'moveHistory', () => ({ error: 'file_replaced' }), 'move'],
    ['a rename', undoRename, 'renameHistory', () => [{ error: 'file_replaced' }], 'rename-batch'],
  ])(
    '%s says that the file was replaced, and keeps its line',
    async (_n, act, list, answer, route) => {
      const item = {
        name: 'A.mkv',
        oldName: 'A.mkv',
        newName: 'B.mkv',
        path: '/a',
        oldPath: '/x/a',
        newPath: '/y/a',
      }
      state[list].value = [{ timestamp: 1, items: [item], cat: 'dl', dest: '/y' }]
      answers[route] = answer

      await undo(act)

      expect(messages()).toContain(fr.mediaManager.errors.file_replaced)
      expect(state[list].value).toHaveLength(1)
    },
  )
})

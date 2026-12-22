/**
 * The screens only ask the server to replace what the user agreed to replace,
 * and say what stayed where it was.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import i18n from '@/i18n'
import fr from '@/locales/fr.json'
import * as state from '@/composables/mediaManagerState'
import { _checkAndMove, execMoveWithOverwrite } from '@/composables/mediaManagerMove'
import { undoMove } from '@/composables/mediaManagerMoveModal'
import { extractFromSubfolders } from '@/composables/mediaManagerMatch'
import { execFolderOrganize } from '@/composables/mediaManagerFolderModal'
import { useToast } from '@/composables/useToast'

vi.mock('@/composables/useConfirm', () => ({ useConfirm: () => async () => true }))

const TEXTS = fr.mediaManager.errors
const { toasts, removeToast } = useToast()
const errorToasts = () => toasts.value.filter(toast => toast.type === 'err').map(t => t.message)
const file = (name, folder) => ({ name, path: `/media/films/${folder}/${name}`, type: 'file' })

// Every request sent, in order; ``answerTo`` gives what the server says to each.
let sent
function server(answerTo) {
  sent = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url, options) => {
      const route = String(url).replace('/api/media/', '')
      const body = options?.body ? JSON.parse(options.body) : null
      sent.push({ route, body })
      return new Response(JSON.stringify(answerTo(route, body) ?? []))
    }),
  )
}
const movesSent = () =>
  sent.filter(s => s.route.startsWith('move')).map(s => [s.route, s.body.src_path])

beforeEach(() => {
  i18n.global.locale.value = 'fr'
  vi.spyOn(console, 'error').mockImplementation(() => {})
  toasts.value.forEach(toast => removeToast(toast.id))
  state.CATS.value = [{ key: 'films', label: 'Films', path: '/media/films' }]
  state.activeCat.value = 'films'
  state.subPath.value = ''
  state.filtered.value = []
  state.checked.value = new Set()
  state.moveHistory.value = []
})
afterEach(() => {
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

describe('media manager — replacing files', () => {
  it('replaces the agreed names only, and each of them once', async () => {
    const files = [file('Episode 1.mkv', 'S01'), file('Episode 1.mkv', 'S02'), file('B.mkv', 'S01')]
    server(route =>
      route === 'check-move-conflicts'
        ? { conflicts: [{ name: 'Episode 1.mkv' }] }
        : { success: true },
    )

    await _checkAndMove(files, '/media/films/All')
    await execMoveWithOverwrite(true)

    expect(movesSent()).toEqual([
      ['move-overwrite', files[0].path],
      ['move', files[1].path],
      ['move', files[2].path],
    ])
  })

  it('replaces nothing when the names already taken could not be checked', async () => {
    server(route =>
      route === 'check-move-conflicts'
        ? { error: 'destination_not_found' }
        : { error: 'destination_exists' },
    )

    await _checkAndMove([file('A.mkv', 'S01')], '/media/films/All')

    expect(movesSent()).toEqual([['move', '/media/films/S01/A.mkv']])
    expect(errorToasts()).toEqual([`A.mkv : ${TEXTS.destination_exists}`])
  })
})

describe('media manager — what stayed in place', () => {
  it('an extraction says why files stayed, once for all of them', async () => {
    state.filtered.value = [{ name: 'S01', path: '/media/films/S01', type: 'folder' }]
    state.checked.value = new Set([0])
    server(route => {
      if (route.endsWith('subpath=S01'))
        return { items: [file('A.mkv', 'S01'), file('B.mkv', 'S01')], hidden: 0 }
      return route === 'move' ? { error: 'destination_exists' } : []
    })

    await extractFromSubfolders()

    expect(movesSent()).toHaveLength(2)
    expect(errorToasts().filter(m => m === TEXTS.destination_exists)).toHaveLength(1)
  })

  it('an undone move keeps in the history what could not go back', async () => {
    const back = { name: 'A.mkv', oldPath: '/media/films/S01/A.mkv', newPath: '/media/films/A.mkv' }
    const stuck = {
      name: 'B.mkv',
      oldPath: '/media/films/S01/B.mkv',
      newPath: '/media/films/B.mkv',
    }
    state.moveHistory.value = [{ timestamp: 1, items: [back, stuck], dest: '/media/films' }]
    server((_route, body) =>
      body?.src_path === stuck.newPath ? { error: 'destination_exists' } : { success: true },
    )

    await undoMove(0)

    expect(state.moveHistory.value.map(entry => entry.items)).toEqual([[stuck]])
    expect(errorToasts()).toContain(TEXTS.destination_exists)
  })

  it('a move undone in full leaves the history', async () => {
    const back = { name: 'A.mkv', oldPath: '/media/films/S01/A.mkv', newPath: '/media/films/A.mkv' }
    state.moveHistory.value = [{ timestamp: 1, items: [back], dest: '/media/films' }]
    server(() => ({ success: true }))

    await undoMove(0)

    expect(state.moveHistory.value).toEqual([])
  })

  it('a move recorded while another is undone stays in the history', async () => {
    const entry = (name, timestamp) => ({
      timestamp,
      items: [{ name, oldPath: `/media/films/S01/${name}`, newPath: `/media/films/${name}` }],
      dest: '/media/films',
    })
    state.moveHistory.value = [entry('A.mkv', 1)]
    server(route => {
      if (route === 'move') state.moveHistory.value.unshift(entry('B.mkv', 2))
      return { success: true }
    })

    await undoMove(0)

    expect(state.moveHistory.value.map(e => e.items[0].name)).toEqual(['B.mkv'])
  })

  it('a folder merged in part is listed again', async () => {
    state.folderTarget.value = { cat: 'films', sub: 'Old' }
    state.folderSeriesName.value = 'New'
    server(route => (route === 'rename-folder' ? { error: 'merge_kept_same_names' } : []))

    await execFolderOrganize()

    expect(errorToasts()).toEqual([TEXTS.merge_kept_same_names])
    expect(sent.at(-1).route.startsWith('files/films')).toBe(true)
  })
})

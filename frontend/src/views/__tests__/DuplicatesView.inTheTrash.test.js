/**
 * Duplicates page: what waits in the trash, its return, and its end. The screen says what is there, and
 * nothing it does not know.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import {
  GB,
  answerYes,
  asked,
  button,
  click,
  closePage,
  find,
  openPage,
  question,
  serve,
  server,
  source,
  texts,
  toasts,
  waiting,
} from './duplicatesTrashPage'

vi.mock('@/composables/useTabSync', async () => {
  const { ref } = await import('vue')
  return { useTabSync: (_ids, first) => ref(first) }
})

beforeEach(serve)
afterEach(closePage)

describe('duplicates page — in the trash', () => {
  it('each file says how long it has left, and what it still takes up', async () => {
    server.trash = [waiting(1), waiting(2, { left: 1 }), waiting(3, { left: 0 })]
    await openPage()

    expect(texts('.trash-title')).toEqual(['Test Movie 1', 'Test Movie 2', 'Test Movie 3'])
    expect(texts('.trash-state')).toEqual([
      'Will be deleted in 12 days',
      'Will be deleted in 1 day',
      'Will be deleted at the next run',
    ])
    expect(find('.trash-sum').textContent.trim()).toBe('3 items, 3 GB')
    expect(texts('.doub-kpi .kpi-val').at(-1)).toBe('3 GB')
  })

  it('names once what has no title and was at the top of its folder', async () => {
    server.trash = [
      waiting(1, { title: '', name: 'Show', folder: '.' }),
      waiting(2, { title: '', name: 'Show', folder: 'series' }),
    ]
    await openPage()
    expect(texts('.trash-title')).toEqual(['Show', 'Show'])
    expect(texts('.trash-file')).toEqual(['series/Show'])
  })

  it.each([
    ['here', { replaced: false }, 'it will not be deleted on its own', ['Put back', 'Delete now']],
    ['here', { replaced: null }, 'could not be checked', ['Put back', 'Delete now']],
    ['returning', {}, 'it can be started again', ['Put back', 'Delete now']],
    ['leaving', {}, 'it will be tried again at the next run', ['Delete now']],
    ['leaving', { replaced: null }, 'it will be tried again at the next run', ['Delete now']],
    ['leaving', { replaced: false }, 'it will not be tried again on its own', ['Delete now']],
    ['missing', {}, 'without MediaKeeper', ['Remove from the list']],
    ['unknown', { title: '' }, 'Unknown origin', ['Put back', 'Delete now']],
  ])(
    'a file that is %s says why it waits, and what can be done',
    async (state, more, said, acts) => {
      server.trash = [waiting(1, { state, ...more })]
      await openPage()

      expect(find('.trash-state-warn').textContent).toContain(said)
      expect(texts('.trash-acts button')).toEqual(acts)
    },
  )

  it('a file put back leaves the list, and says the name it came back under', async () => {
    server.trash = [waiting(1), waiting(2)]
    await openPage()

    await click(button('Put back'))
    expect(asked('/trash/restore')).toEqual([{ ids: ['1'.repeat(32)] }])
    expect(texts('.trash-title')).toEqual(['Test Movie 2'])
    expect(toasts()).toEqual(['movie1.mkv: put back'])

    server.comesBackAs = 'movie2 (MediaKeeper).mkv'
    await click(button('Put back'))
    expect(toasts()[1]).toContain('came back as "movie2 (MediaKeeper).mkv"')
    expect(texts('.mk-empty-title')).toContain('The trash is empty')
  })

  it('a file put back may be a copy again: the titles are read again', async () => {
    server.trash = [waiting(1)]
    server.titles = []
    await openPage()
    expect(texts('.doub-filename')).toEqual([])

    server.titles = [
      { id: 'm1', title: 'Test Movie 1', sources: [source('a.mkv', GB), source('movie1.mkv', GB)] },
    ]
    await click(button('Put back'))

    expect(texts('.doub-filename')).toEqual(['a.mkv', 'movie1.mkv'])
  })

  it('an answer that comes late does not bring back what is gone', async () => {
    server.trash = [waiting(1)]
    await openPage()
    let release
    const late = { items: [...server.trash], silent: [], task: null }
    server.hold = new Promise(resolve => (release = () => resolve(late)))
    await click(button('Empty the trash'))
    await answerYes() // reads the trash again, on a disk that takes its time
    expect(texts('.trash-title')).toEqual([]) // what the server said is enough to know it
    server.hold = null
    server.trash = [waiting(2)]
    await click(find('.doub-delete-btn'))
    await answerYes() // and once more, at once
    expect(texts('.trash-title')).toEqual(['Test Movie 2'])

    release()
    await flushPromises()

    expect(texts('.trash-title')).toEqual(['Test Movie 2'])
  })

  it('emptying it asks first, and sends what was on screen, by twenties', async () => {
    server.trash = Array.from({ length: 25 }, (_, n) =>
      waiting(1, { id: String(n).padStart(32, '0') }),
    )
    const shown = server.trash.map(({ id }) => id)
    await openPage()

    await click(button('Empty the trash'))
    expect(question()).toBe('Permanently delete 25 items and free 25 GB?')
    expect(texts('.mk-confirm-items li')[0]).toBe('Test Movie 1 · movie1.mkv')
    expect(asked('/trash/delete')).toEqual([])
    server.trash = [...server.trash, waiting(2)] // put there since
    await answerYes()

    expect(asked('/trash/delete').map(({ ids }) => ids.length)).toEqual([20, 5])
    expect(asked('/trash/delete').flatMap(({ ids }) => ids)).toEqual(shown)
    expect(texts('.trash-title')).toEqual(['Test Movie 2'])
    expect(toasts()).toEqual(['25 items deleted'])
  })

  it.each([
    [[{}], ''],
    [[{}, {}], ''],
    [[{ replaced: false }], 'was not found as it was: this may be your last copy.'],
    [
      [{}, { replaced: false }, { state: 'unknown', replaced: false }],
      'For 2 of them, the version that was kept was not found as it was: these may be your last copies.',
    ],
    [[{}, { state: 'missing', replaced: false }], ''],
  ])('to delete what may be the last copy is asked as such: %o', async (entries, said) => {
    server.trash = entries.map((more, n) => waiting(n + 1, more))
    await openPage()

    await click(button('Empty the trash'))
    if (said) expect(question()).toContain(said)
    else expect(question()).not.toContain('last cop')
    await click(button('Cancel', find('.mk-confirm-panel')))
    await click(button('Delete now'))

    expect(question().includes('this may be your last copy')).toBe(entries[0].replaced === false)
  })

  it('a file that left by another way is only taken off the list, and frees nothing', async () => {
    server.trash = [waiting(1, { state: 'missing', size: 0 }), waiting(2)]
    await openPage()
    expect(find('.trash-sum').textContent.trim()).toBe('1 item, 1 GB')
    expect(texts('.trash-meta .hist-size')).toEqual(['1 GB'])

    await click(button('Remove from the list'))

    expect(find('.mk-confirm-message')).toBeNull()
    expect([asked('/trash/delete'), asked('/trash/forget')]).toEqual([
      [],
      [{ ids: ['1'.repeat(32)] }],
    ])
    expect(toasts()).toEqual(['Line removed from the list'])
    expect(texts('.trash-title')).toEqual(['Test Movie 2'])
  })

  it('a file that came back meanwhile is not taken off the list', async () => {
    server.trash = [waiting(1, { state: 'missing', size: 0 })]
    await openPage()
    server.trash = [waiting(1)]

    await click(button('Remove from the list'))

    expect(toasts()).toEqual([
      '1 item stays in the trash. It is there after all: nothing was removed.',
    ])
    expect(texts('.trash-acts button')).toEqual(['Put back', 'Delete now'])
  })

  it('emptying it counts the files that are there, and clears the lines of the others', async () => {
    server.trash = [waiting(1, { state: 'missing', size: 0 }), waiting(2)]
    await openPage()

    await click(button('Empty the trash'))
    expect(question()).toBe('Permanently delete 1 item and free 1 GB?')
    await answerYes()

    expect(toasts()).toEqual(['1 item deleted', 'Line removed from the list'])
    expect(texts('.mk-empty-title')).toContain('The trash is empty')
  })

  it('what is no longer there is not said to stay, nor lost when its disk is unplugged', async () => {
    server.trash = [waiting(1)]
    await openPage()
    server.trash = [] // another administrator was faster, or the disk went with its trash
    await click(button('Put back'))

    expect(toasts()).toEqual([
      '1 item is no longer in the trash: put back, deleted, or its disk is unplugged.',
    ])
    expect(texts('.mk-empty').join()).toContain('An unplugged disk takes its trash with it')
  })

  it('what stays says why', async () => {
    server.trash = [waiting(1)]
    server.refuses = 'restore_failed'
    await openPage()
    await click(button('Put back'))

    expect(toasts()).toEqual([
      '1 item stays in the trash. Check the access rights of the original folder.',
    ])
    expect(texts('.trash-title')).toEqual(['Test Movie 1'])
  })

  it.each([
    [
      { silent: ['Films', 'Series'].map(name => ({ name, media_folder: `/media/${name}` })) },
      'These media folders do not answer, their files are not shown: Films, Series.',
    ],
    [{ task: 'off' }, 'its task is off in the Scheduler'],
    [{ task: 'held' }, 'A test instance never empties the trash'],
    [{ task: 'slow' }, 'does not run every day'],
    [
      { settings: { on: false, days: 30 } },
      'Those that are here will leave at the end of their time',
    ],
  ])('what is not as usual is said above the list: %o', async (state, said) => {
    Object.assign(server, { trash: [waiting(1)], ...state })
    await openPage()

    expect(texts('.doub-notice').join(' ')).toContain(said)
  })

  it('a trash that could not be read is no empty one', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    server.down = ['/trash']
    await openPage()
    expect(texts('.doub-notice')).toEqual([expect.stringContaining('The trash could not be read.')])
    expect(texts('.mk-empty-title')).not.toContain('The trash is empty')
    expect(texts('.doub-kpi .kpi-val').at(-1)).toBe('—')

    server.down = []
    await click(button('Retry'))
    expect(texts('.mk-empty-title')).toContain('The trash is empty')
  })
})

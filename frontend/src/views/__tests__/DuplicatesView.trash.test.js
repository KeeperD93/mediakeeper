/**
 * Duplicates page: a file goes to the trash, and the screen never says it is gone for good, nor that its
 * space is freed, before it is.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import {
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
  texts,
  tick,
  toasts,
  waiting,
} from './duplicatesTrashPage'

vi.mock('@/composables/useTabSync', async () => {
  const { ref } = await import('vue')
  return { useTabSync: (_ids, first) => ref(first) }
})

beforeEach(serve)
afterEach(closePage)

describe('duplicates page — to the trash', () => {
  it.each([
    ['one file', () => find('.doub-delete-btn'), 1, 'File moved to the trash'],
    ['the other versions', () => find('.doub-keep-btn'), 2, '2 versions moved to the trash'],
    ['by the rules', () => find('.doub-btn-accent'), 2, '2 files moved to the trash by the rules'],
  ])('%s: the question says for how long, and that the space waits', async (_, from, n, said) => {
    await openPage()

    await click(from())
    expect(question()).toContain('In the trash for 30 days. The space is only freed afterwards.')
    expect(question()).not.toContain('ermanently')
    await click(button('Move to the trash', find('.mk-confirm-panel')))

    const [{ for_good, copies }] = asked('/delete')
    expect([for_good, copies.length]).toEqual([false, n])
    expect(toasts()).toEqual([said])
  })

  it('a box under the question deletes right away, and the question says so', async () => {
    await openPage()

    await click(find('.doub-delete-btn'))
    await tick()
    expect(question()).toBe('Permanently delete this file?')
    expect(find('.mk-confirm-btn-confirm').textContent.trim()).toBe('Delete')
    await answerYes()

    expect(asked('/delete')[0].for_good).toBe(true)
    expect(toasts()).toEqual(['File deleted'])
  })

  it('the box is never left ticked for the next file', async () => {
    await openPage()
    await click(find('.doub-delete-btn'))
    await tick()
    await click(button('Cancel', find('.mk-confirm-panel')))

    await click(find('.doub-delete-btn'))

    expect(find('.mk-confirm-option input').checked).toBe(false)
    expect(find('.mk-confirm-btn-confirm').textContent.trim()).toBe('Move to the trash')
  })

  it('turned off, the page deletes for good and says so', async () => {
    server.settings = { on: false, days: 30 }
    await openPage()

    await click(find('.doub-delete-btn'))
    expect(question()).toBe('Permanently delete this file?')
    expect(find('.mk-confirm-option')).toBeNull()
    await answerYes()

    expect(asked('/delete')[0].for_good).toBe(true)
  })

  it('turned off meanwhile by another: nothing goes, and the next question is true', async () => {
    await openPage()
    await click(find('.doub-delete-btn'))
    server.settings = { on: false, days: 30 }
    server.answer = () => ({ error: 'trash_off' })
    await answerYes()
    expect(toasts()[0]).toContain('Another administrator has just turned the trash off')
    expect(texts('.doub-filename')).toHaveLength(3)

    await click(find('.doub-delete-btn'))

    expect(question()).toBe('Permanently delete this file?')
  })

  it('the question says the days of now, not those of when the page was opened', async () => {
    await openPage()
    server.settings = { on: true, days: 5 }

    await click(find('.doub-delete-btn'))

    expect(question()).toBe('In the trash for 5 days. The space is only freed afterwards.')
  })

  it('without the settings, no question is asked: it could not say what happens', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    server.down = ['/trash', '/trash/settings']
    await openPage()

    await click(find('.doub-delete-btn'))

    expect(find('.mk-confirm-message')).toBeNull()
    expect(toasts()[0]).toContain('nothing was deleted')

    server.down = []
    await click(find('.doub-delete-btn'))
    expect(question()).toContain('In the trash for 30 days.')
  })

  it('a disk that takes no trash says what to do', async () => {
    server.answer = () => ({ error: 'trash_refused' })
    await openPage()
    await click(find('.doub-delete-btn'))
    await answerYes()

    expect(toasts()[0]).toBe(
      '1 file not deleted. No trash is possible on this disk. Add this folder to the media folders, or tick "Delete right away".',
    )
  })
})

describe('duplicates page — the settings of the trash', () => {
  const days = () => find('.trash-days')
  const type = async value => {
    await click(days())
    days().value = value
    days().dispatchEvent(new Event('input'))
    days().dispatchEvent(new Event('change'))
    await flushPromises()
  }

  it('are saved as they change, with what they replace', async () => {
    await openPage()

    await type('90')
    await click(find('.trash-settings .mk-toggle'))

    expect(asked('/trash/settings')).toEqual([
      { on: true, days: 90, replaces: { on: true, days: 30 } },
      { on: false, days: 90, replaces: { on: true, days: 90 } },
    ])
    expect(toasts()).toEqual(['Trash setting saved', 'Trash setting saved'])
  })

  it.each(['0', '366', '', '2.5'])(
    'a number of days that makes no sense (%s) is given back',
    async value => {
      await openPage()

      await type(value)

      expect(asked('/trash/settings')).toEqual([])
      expect(days().value).toBe('30')
    },
  )

  it('a shorter time says how many files it lets go, and a no gives the former one back', async () => {
    // The third waits for a version that is gone.
    server.trash = [
      waiting(1, { left: 10, counted: 20 }),
      waiting(2, { left: 25, counted: 5 }),
      waiting(3, { left: 1, counted: 29, replaced: false }),
    ]
    await openPage()

    await type('15')
    expect(question()).toContain('1 file will be deleted at the next run.')
    await click(button('Cancel', find('.mk-confirm-panel')))
    expect(asked('/trash/settings')).toEqual([])
    expect(days().value).toBe('30')

    await type('15')
    await answerYes()
    expect(asked('/trash/settings')).toHaveLength(1)
  })

  it('a shorter time is told of too when another administrator has just changed it', async () => {
    server.settings = { on: true, days: 90 }
    server.trash = [waiting(1, { left: 78, counted: 12 })]
    await openPage()
    server.settings = { on: true, days: 30 }
    await click(find('.doub-delete-btn')) // reads the settings again, not the list
    await click(button('Cancel', find('.mk-confirm-panel')))

    await type('10')

    expect(question()).toContain('1 file will be deleted at the next run.')
  })

  it('counts a file one day short of the new time: the next run is that day', async () => {
    server.settings = { on: true, days: 90 }
    server.trash = [waiting(1, { left: 81, counted: 9 }), waiting(2, { left: 82, counted: 8 })]
    await openPage()

    await type('10')

    expect(question()).toContain('1 file will be deleted at the next run.')
  })

  it('counts a file the list held for due, when a longer time was chosen since', async () => {
    server.settings = { on: true, days: 10 }
    server.trash = [waiting(1, { left: 1, counted: 9 })]
    await openPage()
    server.settings = { on: true, days: 90 }
    await click(find('.doub-delete-btn')) // reads the settings again, not the list
    await click(button('Cancel', find('.mk-confirm-panel')))

    await type('10')

    expect(question()).toContain('1 file will be deleted at the next run.')
  })

  it.each([
    ['is still being read', () => (server.hold = new Promise(() => {}))],
    ['could not be read', () => (server.down = ['/trash'])],
    ['lacks a folder', () => (server.silent = [{ name: 'Films', media_folder: '/media' }])],
  ])('a list that %s cannot say how many: the question says which ones', async (_, unread) => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    server.settings = { on: true, days: 90 }
    unread()
    await openPage()

    await type('10')
    expect(question()).toContain('those that have been there for 10 days or more will be deleted')
    await click(button('Cancel', find('.mk-confirm-panel')))
    expect(asked('/trash/settings')).toEqual([])
    expect(days().value).toBe('90')

    // Turned off, the trash keeps its days: there is nothing to warn of.
    await click(find('.trash-settings .mk-toggle'))
    expect(asked('/trash/settings')).toEqual([
      { on: false, days: 90, replaces: { on: true, days: 90 } },
    ])
  })

  it('asks nothing when no file goes sooner than it would have', async () => {
    server.settings = { on: true, days: 90 }
    server.trash = [waiting(1, { left: 82, counted: 8 }), waiting(2, { left: 1, counted: 89 })]
    await openPage()

    await type('10')

    expect(find('.mk-confirm-message')).toBeNull()
    expect(asked('/trash/settings')).toHaveLength(1)
  })
})

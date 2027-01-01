/**
 * Duplicates page: a file goes to the trash and comes back, and the screen never says it is gone
 * for good, nor that its space is freed, before it is.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import i18n from '@/i18n'
import { useToast } from '@/composables/useToast'
import DuplicatesView from '@/views/DuplicatesView.vue'
import MkConfirmDialog from '@/components/common/MkConfirmDialog.vue'

vi.mock('@/composables/useTabSync', async () => {
  const { ref } = await import('vue')
  return { useTabSync: (_ids, first) => ref(first) }
})

const GB = 1024 ** 3
const source = (name, size) => ({
  path: `/media/${name}`,
  name,
  size_bytes: size,
  height: 1080,
  audio: ['eng'],
  subtitles: [],
})
const waiting = (id, more = {}) => ({
  id: String(id).repeat(32),
  state: 'here',
  title: `Test Movie ${id}`,
  name: `movie${id}.mkv`,
  folder: 'Films',
  media_folder: '/media',
  size: GB,
  at: 1_800_000_000,
  left: 12,
  replaced: true,
  ...more,
})

// The server, as far as this page can tell.
let server
let sent
let mounted

const find = selector => document.querySelector(selector)
const click = async element => {
  element.click()
  await flushPromises()
}
const button = (label, root = document) =>
  [...root.querySelectorAll('button')].find(b => b.textContent.trim() === label)
const texts = selector => [...document.querySelectorAll(selector)].map(el => el.textContent.trim())
const toasts = () => useToast().toasts.value.map(toast => toast.message)
const question = () => find('.mk-confirm-message').textContent.trim()
const answerYes = () => click(find('.mk-confirm-btn-confirm'))
const tick = async () => {
  const box = find('.mk-confirm-option input')
  box.checked = true
  box.dispatchEvent(new Event('change'))
  await flushPromises()
}
const asked = route => sent.filter(([at]) => at === route).map(([, body]) => body)

const ROUTES = {
  '': () => server.titles,
  '/rules': () => ({ rules: [{ field: 'keep_largest', value: '' }] }),
  '/ignored': () => [],
  '/history': () => ({ items: [], has_more: false }),
  '/history/stats': () => ({ total_deleted: 0, total_bytes_freed: 0 }),
  '/trash': () => ({
    items: server.trash,
    silent: server.silent,
    task: server.task,
  }),
  '/trash/settings': body => {
    if (body) server.settings = { on: body.on, days: body.days }
    return server.settings
  },
  '/delete': ({ copies }) => ({ results: copies.map(server.answer) }),
  '/trash/restore': ({ ids }) => ({
    results: ids.map(id => {
      const entry = server.trash.find(one => one.id === id)
      server.trash = server.trash.filter(one => one !== entry)
      return entry
        ? { success: true, name: server.comesBackAs ?? entry.name }
        : { error: 'already_done' }
    }),
  }),
  '/trash/delete': ({ ids }) => {
    server.trash = server.trash.filter(({ id }) => !ids.includes(id))
    return { results: ids.map(() => ({ success: true, name: 'movie.mkv' })) }
  },
}

async function openPage() {
  // The real texts: what the page promises is in them.
  const global = { plugins: [i18n], mocks: { $t: i18n.global.t } }
  mounted = [MkConfirmDialog, DuplicatesView].map(component =>
    mount(component, { global, attachTo: document.body }),
  )
  await flushPromises()
}

beforeEach(() => {
  i18n.global.locale.value = 'en'
  sent = []
  server = {
    titles: [
      {
        id: 'm1',
        title: 'Test Movie',
        copies: 3,
        sources: [source('big.mkv', 9 * GB), source('small.mkv', GB), source('tiny.mkv', GB / 2)],
      },
    ],
    trash: [],
    silent: [],
    task: null,
    settings: { on: true, days: 30 },
    answer: () => ({ success: true }),
    down: [],
  }
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url, options) => {
      const route = String(url).replace('/api/duplicates', '').split('?')[0]
      if (server.down.includes(route)) throw new TypeError('Failed to fetch')
      const body = options?.body && JSON.parse(options.body)
      if (body) sent.push([route, body])
      if (route === '/trash' && server.hold) return new Response(JSON.stringify(await server.hold))
      return new Response(JSON.stringify(ROUTES[route](body)))
    }),
  )
})
afterEach(async () => {
  find('.mk-confirm-btn-cancel')?.click() // a question left open would wait for the next test
  await flushPromises()
  mounted.forEach(wrapper => wrapper.unmount())
  const { toasts: shown, removeToast } = useToast()
  shown.value.forEach(toast => removeToast(toast.id))
  localStorage.clear()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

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
    expect(find('.trash-sum').textContent.trim()).toBe('3 files, 3 GB')
    expect(texts('.doub-kpi .kpi-val').at(-1)).toBe('3 GB')
  })

  it.each([
    ['here', { replaced: false }, 'it will not be deleted on its own', ['Put back', 'Delete now']],
    ['returning', {}, 'it can be started again', ['Put back', 'Delete now']],
    ['leaving', {}, 'it will end on its own', ['Delete now']],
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
    expect(question()).toBe('Permanently delete 25 files and free 25 GB?')
    expect(texts('.mk-confirm-items li')[0]).toBe('Test Movie 1 · movie1.mkv')
    expect(asked('/trash/delete')).toEqual([])
    server.trash = [...server.trash, waiting(2)] // put there since
    await answerYes()

    expect(asked('/trash/delete').map(({ ids }) => ids.length)).toEqual([20, 5])
    expect(asked('/trash/delete').flatMap(({ ids }) => ids)).toEqual(shown)
    expect(texts('.trash-title')).toEqual(['Test Movie 2'])
    expect(toasts()).toEqual(['25 files deleted'])
  })

  it('what stays says why', async () => {
    server.trash = [waiting(1)]
    await openPage()
    server.trash = [] // another administrator was faster
    await click(button('Put back'))

    expect(toasts()).toEqual(['1 file stays in the trash. Already put back, or already deleted.'])
  })

  it.each([
    [
      { silent: ['Films', 'Series'] },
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
    // Waiting for 20 and 5 days; the third waits for a version that is gone.
    server.trash = [
      waiting(1, { left: 10 }),
      waiting(2, { left: 25 }),
      waiting(3, { left: 1, replaced: false }),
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
})

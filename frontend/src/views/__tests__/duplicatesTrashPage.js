/** The Duplicates page, every child mounted, over a server that keeps a trash. */
import { vi } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import i18n from '@/i18n'
import { useToast } from '@/composables/useToast'
import DuplicatesView from '@/views/DuplicatesView.vue'
import MkConfirmDialog from '@/components/common/MkConfirmDialog.vue'

export const GB = 1024 ** 3
export const source = (name, size) => ({
  path: `/media/${name}`,
  name,
  size_bytes: size,
  height: 1080,
  audio: ['eng'],
  subtitles: [],
})
export const waiting = (id, more = {}) => ({
  id: String(id).repeat(32),
  state: 'here',
  title: `Test Movie ${id}`,
  name: `movie${id}.mkv`,
  folder: 'Films',
  media_folder: '/media',
  size: GB,
  at: 1_800_000_000,
  left: 12,
  counted: 18,
  replaced: true,
  ...more,
})

/** The server, as far as this page can tell, and what it was sent: ``[route, body]``. */
export const server = {}
export const sent = []
let mounted

export const find = selector => document.querySelector(selector)
export const click = async element => {
  element.click()
  await flushPromises()
}
export const button = (label, root = document) =>
  [...root.querySelectorAll('button')].find(b => b.textContent.trim() === label)
export const texts = selector =>
  [...document.querySelectorAll(selector)].map(el => el.textContent.trim())
export const toasts = () => useToast().toasts.value.map(toast => toast.message)
export const question = () => find('.mk-confirm-message').textContent.trim()
export const answerYes = () => click(find('.mk-confirm-btn-confirm'))
export const tick = async () => {
  const box = find('.mk-confirm-option input')
  box.checked = true
  box.dispatchEvent(new Event('change'))
  await flushPromises()
}
export const asked = route => sent.filter(([at]) => at === route).map(([, body]) => body)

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
      if (server.refuses) return { error: server.refuses }
      const entry = server.trash.find(one => one.id === id)
      server.trash = server.trash.filter(one => one !== entry)
      return entry
        ? { success: true, name: server.comesBackAs ?? entry.name }
        : { error: 'already_done' }
    }),
  }),
  '/trash/forget': ({ ids }) => ({
    results: ids.map(id => {
      const entry = server.trash.find(one => one.id === id)
      if (entry.state !== 'missing') return { error: 'still_in_trash' }
      server.trash = server.trash.filter(one => one !== entry)
      return { success: true, name: entry.name }
    }),
  }),
  '/trash/delete': ({ ids }) => {
    server.trash = server.trash.filter(({ id }) => !ids.includes(id))
    return { results: ids.map(() => ({ success: true, name: 'movie.mkv' })) }
  },
}

/** To be called before each test. */
export function serve() {
  i18n.global.locale.value = 'en'
  sent.length = 0
  Object.keys(server).forEach(key => delete server[key])
  Object.assign(server, {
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
  })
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
}

export async function openPage() {
  // The real texts: what the page promises is in them.
  const global = { plugins: [i18n], mocks: { $t: i18n.global.t } }
  mounted = [MkConfirmDialog, DuplicatesView].map(component =>
    mount(component, { global, attachTo: document.body }),
  )
  await flushPromises()
}

/** To be called after each test. */
export async function closePage() {
  find('.mk-confirm-btn-cancel')?.click() // a question left open would wait for the next test
  await flushPromises()
  mounted.forEach(wrapper => wrapper.unmount())
  const { toasts: shown, removeToast } = useToast()
  shown.value.forEach(toast => removeToast(toast.id))
  localStorage.clear()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
}

/** The page of the new media manager, every child mounted, over a server that answers by route. */
import { vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createMemoryHistory, createRouter } from 'vue-router'
import i18n from '@/i18n'
import FileManagerView from '@/views/FileManagerView.vue'
import MkConfirmDialog from '@/components/common/MkConfirmDialog.vue'
import { useToast } from '@/composables/useToast'

const { toasts, removeToast } = useToast()
export const messages = () => toasts.value.map(toast => toast.message)

export const PLACES = [
  { key: 'downloads', label: 'Downloads', path: '/media/downloads' },
  { key: 'series', label: 'Series', path: '/media/series' },
]
const named = (path, more) => ({ name: path.split('/').at(-1), path, mtime: 1, ...more })
export const folder = (path, season = null) => named(path, { type: 'folder', size: 0, season })
export const file = (path, more = {}) => named(path, { type: 'file', size: 1024, ...more })
export const listing = (items, more = {}) => ({
  items,
  others: [],
  unnamed: 0,
  unreadable: 0,
  siblings: [],
  ...more,
})

export const NAMING = {
  language: '',
  digits: 2,
  series: '{title} - S{season}E{episode} - {name}',
  movie: '{title} ({year})',
  rules: [],
  saved: [],
}
const NO_NAMES = { files: [], titles: [], is_silent: false, is_partial: false }

export const lines = () => [...document.querySelectorAll('.fm-line')]
export const names = () => lines().map(one => one.querySelector('.fm-name').title)
export const tickedNames = () =>
  lines()
    .filter(one => one.classList.contains('on'))
    .map(one => one.querySelector('.fm-name').title)
export const line = name => lines().find(one => one.querySelector('.fm-name').title === name)
export const button = label =>
  [...document.querySelectorAll('button')].find(
    one => (one.getAttribute('aria-label') ?? one.textContent).trim() === label,
  )
export async function click(element, init = {}) {
  element.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, ...init }))
  await flushPromises()
}
export async function press(key, init = {}, element = document.activeElement) {
  element.dispatchEvent(
    new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true, ...init }),
  )
  await flushPromises()
}

/** An answer that waits for the function returned to be called. */
export function held(answer) {
  let release
  const released = new Promise(resolve => (release = resolve))
  return [
    async () => {
      await released
      return answer
    },
    async () => {
      release()
      await flushPromises()
    },
  ]
}

/** A server that says no, with a code. */
export const refusal = (status, detail) =>
  new Response(JSON.stringify({ detail }), {
    status,
    headers: { 'content-type': 'application/json' },
  })

/**
 * ``answers`` maps an address to what it answers, or to a function of the query and the body; an
 * ``Error`` is a server that fails, a ``TypeError`` one whose answer is lost. ``server``: these answers,
 * to change them later. ``sent`` lists what the page asked to change.
 */
export async function openFileManager(answers, query = {}) {
  const sent = []
  const all = {
    '/api/media/categories': PLACES,
    '/api/media/naming': NAMING,
    '/api/media/naming/propose': NO_NAMES,
    '/api/duplicates/trash/settings': { on: true, days: 30 },
    ...answers,
  }
  vi.stubGlobal(
    'fetch',
    vi.fn(async (address, { method = 'GET', body } = {}) => {
      const url = new URL(address, 'http://localhost')
      const parsed = body ? JSON.parse(body) : undefined
      if (method !== 'GET') sent.push([method, url.pathname, parsed])
      const answer = all[`${method} ${url.pathname}`] ?? all[url.pathname] ?? {}
      const given = typeof answer === 'function' ? await answer(url.searchParams, parsed) : answer
      if (given instanceof TypeError) throw given
      if (given instanceof Response) return given
      if (given instanceof Error) return new Response('{"detail":"boom"}', { status: 500 })
      return new Response(JSON.stringify(given), {
        headers: { 'content-type': 'application/json' },
      })
    }),
  )
  vi.stubGlobal(
    'IntersectionObserver',
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  )
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/media-manager', component: FileManagerView }],
  })
  await router.push({ path: '/media-manager', query })
  const page = mount(
    {
      components: { FileManagerView, MkConfirmDialog },
      template: '<FileManagerView /><MkConfirmDialog />',
    },
    {
      attachTo: document.body,
      global: {
        plugins: [router, i18n],
        // Its own texts and its windows on the page, where the test setup stubs both.
        mocks: { $t: i18n.global.t },
        stubs: { Teleport: false, transition: false },
      },
    },
  )
  await flushPromises()
  return {
    sent,
    server: all,
    router,
    async go(to) {
      await router.push({ path: '/media-manager', query: to })
      await flushPromises()
    },
    close() {
      page.unmount()
      toasts.value.slice().forEach(toast => removeToast(toast.id))
      vi.unstubAllGlobals()
      document.body.innerHTML = ''
    },
  }
}

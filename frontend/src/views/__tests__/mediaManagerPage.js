/** The real media manager page, every child mounted, over a server that answers by route. */
import { vi } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import i18n from '@/i18n'
import fr from '@/locales/fr.json'
import * as state from '@/composables/mediaManagerState'
import MediaManagerView from '@/views/MediaManagerView.vue'
import MkConfirmDialog from '@/components/common/MkConfirmDialog.vue'
import { useToast } from '@/composables/useToast'
import { NAMING, usualNames } from './usualNames'

const TABS = [
  { key: 'dl', label: 'Downloads', path: '/media/dl' },
  { key: 'movies', label: 'Movies', path: '/media/movies' },
  { key: 'series', label: 'Series', path: '/media/series' },
]
// Asked on the way, without a file at stake: left out of ``page.asked``.
const READS = /^(tags|check-move-conflicts|folder-contents|naming)/

const { toasts, removeToast } = useToast()

export const file = (name, dir) => ({ name, path: `${dir}/${name}`, type: 'file', size: 1 })
export const folder = (name, dir) => ({ name, path: `${dir}/${name}`, type: 'folder', size: 0 })

/** The form of a media manager text for one or several, its values filled in. */
export const text = (key, form, values = {}) =>
  Object.entries(values).reduce(
    (sentence, [name, value]) => sentence.replace(`{${name}}`, value),
    fr.mediaManager[key].split(' | ')[form],
  )

export const messages = () => toasts.value.map(toast => toast.message)

const rows = () => [...document.querySelectorAll('.mm-file-row')]
export const listed = () => rows().map(row => row.querySelector('.mm-fname').title)
export const row = name => rows().find(r => r.querySelector('.mm-fname').title === name)

export async function click(target) {
  const element = typeof target === 'string' ? document.querySelector(target) : target
  element.click()
  await flushPromises()
}
export async function fire(element, type, init) {
  element.dispatchEvent(new MouseEvent(type, { bubbles: true, cancelable: true, ...init }))
  await flushPromises()
}
export const tick = name => fire(row(name), 'click', { detail: 1 })
export const enter = name => fire(row(name), 'click', { detail: 2 })

/** An answer that waits for the returned ``release()``. */
export function hold(answers, route, answer) {
  let release
  const released = new Promise(resolve => (release = resolve))
  answers[route] = async body => {
    await released
    return typeof answer === 'function' ? answer(body) : answer
  }
  return async () => {
    release()
    await flushPromises()
  }
}

const listing = answer => (Array.isArray(answer) ? { items: answer, hidden: 0 } : answer)

/**
 * ``answers`` maps a route to its answer, or to a function giving it (a folder's
 * may be its bare items); ``asked`` lists what the page asked the server to do,
 * in order, as ``[route, body]``.
 */
export async function mountMediaManager(answers) {
  const asked = []
  const defaults = {
    categories: TABS,
    'check-move-conflicts': { conflicts: [] },
    naming: NAMING,
    'naming/write': usualNames,
    'folder-contents': { files: 0, hidden: 0, complete: true },
    'delete-batch': body => ({ results: body.paths.map(path => ({ path, success: true })) }),
  }
  TABS.forEach(tab => {
    defaults[`rootpath/${tab.key}`] = { path: tab.path }
    defaults[`files/${tab.key}`] = []
  })
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url, options) => {
      const route = decodeURIComponent(String(url).replace('/api/media/', ''))
      const body = options?.body ? JSON.parse(options.body) : null
      if (options?.method === 'POST' && !READS.test(route)) asked.push([route, body])
      let answer = answers[route] ?? defaults[route] ?? {}
      if (typeof answer === 'function') answer = await answer(body)
      return new Response(JSON.stringify(route.startsWith('files/') ? listing(answer) : answer))
    }),
  )
  vi.stubGlobal(
    'ResizeObserver',
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  )
  i18n.global.locale.value = 'fr'
  localStorage.clear()
  toasts.value.forEach(toast => removeToast(toast.id))
  state.subPath.value = ''
  state.multiCatMode.value = false
  state.checked.value = new Set()
  state.newNames.value = []
  state.selectedTmdb.value = null
  state.modalMoveShow.value = false
  state.showMoveConflictModal.value = false
  state.modalConfirm.value = { show: false, lines: [] }
  state.sortMode.value = 'name-asc'
  state.searchType.value = 'movie'
  state.dragSources.value = []
  state.namingSettings.value = null
  // The page's own texts and its menus on <body>, where the test setup stubs both.
  const global = {
    plugins: [i18n],
    mocks: { $t: i18n.global.t },
    stubs: { Teleport: false, transition: false },
  }
  // The dialog belongs to the application: it stays when the page is left.
  const dialog = mount(MkConfirmDialog, { global, attachTo: document.body })
  let view = mount(MediaManagerView, { global, attachTo: document.body })
  await flushPromises()

  return {
    asked,
    // The confirmation on screen, ``null`` when there is none.
    question() {
      const panel = document.querySelector('.mk-confirm-panel')
      return (
        panel && {
          message: panel.querySelector('.mk-confirm-message').textContent.trim(),
          items: [...panel.querySelectorAll('.mk-confirm-items li')].map(li => li.textContent),
          detail: panel.querySelector('.mk-confirm-detail')?.textContent.trim() ?? null,
          acceptable: !panel.querySelector('.mk-confirm-btn-confirm').disabled,
        }
      )
    },
    // From the focused element, as a browser does. ``repeat``: the key is held down.
    async press(key, { repeat = false } = {}) {
      const target = document.activeElement ?? document.body
      target.dispatchEvent(
        new KeyboardEvent('keydown', { key, repeat, bubbles: true, cancelable: true }),
      )
      await flushPromises()
    },
    unmount() {
      // The prompt outlives the page: left open, it would hold the next one's keys.
      document.querySelector('.mk-confirm-btn-cancel')?.click()
      this.leave()
      dialog.unmount()
      vi.unstubAllGlobals()
    },
    leave() {
      view?.unmount()
      view = null
    },
    async comeBack() {
      view = mount(MediaManagerView, { global, attachTo: document.body })
      await flushPromises()
    },
  }
}

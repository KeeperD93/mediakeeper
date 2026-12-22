/**
 * The page's shortcuts wait behind an open window, and a deletion covers the
 * files that were selected when it was asked, whatever the list became since.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { shallowMount, mount, flushPromises } from '@vue/test-utils'
import i18n from '@/i18n'
import * as state from '@/composables/mediaManagerState'
import MediaManagerView from '@/views/MediaManagerView.vue'
import MkConfirmDialog from '@/components/common/MkConfirmDialog.vue'

const file = (name, folder) => ({ name, path: `/media/${folder}/${name}`, type: 'file' })
const MOVIES = [file('Test Movie 1.mkv', 'movies'), file('Test Movie 2.mkv', 'movies')]
const SHOWS = [file('Test Show 1.mkv', 'shows'), file('Test Show 2.mkv', 'shows')]
const TABS = [
  { key: 'movies', label: 'Movies', path: '/media/movies' },
  { key: 'shows', label: 'Shows', path: '/media/shows' },
]

let deleted
let mounted

// From the focused element, as a browser does.
async function press(key) {
  const target = document.activeElement ?? document.body
  target.dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true }))
  await flushPromises()
}

beforeEach(async () => {
  deleted = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url, options) => {
      const route = String(url).replace('/api/media/', '')
      let body = []
      if (route === 'delete-batch') {
        deleted.push(JSON.parse(options.body).paths)
        body = { results: [{ success: true }, { success: true }] }
      } else if (route.startsWith('categories')) body = TABS
      else if (route.startsWith('files/movies')) body = { items: MOVIES, hidden: 0 }
      else if (route.startsWith('files/shows')) body = { items: SHOWS, hidden: 0 }
      return new Response(JSON.stringify(body))
    }),
  )
  state.activeCat.value = 'movies'
  state.subPath.value = ''
  const global = { plugins: [i18n] }
  mounted = [
    mount(MkConfirmDialog, { global, attachTo: document.body }),
    shallowMount(MediaManagerView, { global, attachTo: document.body }),
  ]
  await flushPromises()
  state.CATS.value = TABS
  state.filtered.value = [...MOVIES]
  state.checked.value = new Set([0, 1])
})
afterEach(() => {
  mounted.forEach(w => w.unmount())
  vi.unstubAllGlobals()
})

const confirmButton = () => document.querySelector('.mk-confirm-btn-confirm')

describe('MediaManagerView — shortcuts', () => {
  it.each(['ArrowRight', 'Backspace', 'Delete', 'Escape'])(
    '%s behind a confirmation leaves the tab and the selection alone',
    async key => {
      await press('Delete')
      expect(confirmButton()).not.toBeNull()

      await press(key)

      expect(state.activeCat.value).toBe('movies')
      expect(state.checked.value.size).toBe(2)
    },
  )

  it('deletes the files that were selected, not those the list shows by then', async () => {
    await press('Delete')
    state.filtered.value = [...SHOWS]

    confirmButton().click()
    await flushPromises()

    expect(deleted).toEqual([MOVIES.map(f => f.path)])
  })

  it('the arrow changes the tab again once the window is closed', async () => {
    await press('Delete')
    await press('Escape')
    expect(confirmButton()).toBeNull()

    await press('ArrowRight')

    expect(state.activeCat.value).toBe('shows')
  })
})

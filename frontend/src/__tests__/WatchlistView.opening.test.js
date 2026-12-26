/** The page of the series opens on a wait, never on "no scan yet" while it has not asked. */
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const api = vi.hoisted(() => ({ apiGet: vi.fn(), apiPost: vi.fn(), apiFetch: vi.fn() }))
vi.mock('@/composables/useApi', async original => ({ ...(await original()), useApi: () => api }))
vi.mock('@/composables/useTabSync', async () => {
  const { ref } = await import('vue')
  return { useTabSync: () => ref('missing') }
})

import i18n from '@/i18n'

const NOTHING_YET = i18n.global.t('watchlist.noScan')
let answers
let page

beforeEach(async () => {
  vi.resetModules()
  answers = {}
  api.apiGet.mockImplementation(url => new Promise(resolve => (answers[url] = resolve)))
  const { default: WatchlistView } = await import('@/views/WatchlistView.vue')
  page = mount(WatchlistView, {
    shallow: true,
    global: { plugins: [i18n], mocks: { $t: i18n.global.t } },
  })
})
afterEach(() => page.unmount())

async function answer(url, body) {
  answers[url](body)
  await flushPromises()
}

it('waits while it reads what is ignored, then while it reads the scan', async () => {
  expect(page.text()).not.toContain(NOTHING_YET)
  await answer('/api/watchlist/ignored', { ignored: [] })
  await answer('/api/watchlist/tracked', [])
  expect(page.text()).not.toContain(NOTHING_YET)

  await answer('/api/watchlist/scan', { series: [], scan_time: null })
  expect(page.text()).toContain(NOTHING_YET)
})

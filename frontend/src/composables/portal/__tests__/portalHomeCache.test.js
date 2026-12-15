/**
 * The home's rows are kept for the tab, so a reader coming back sees them at
 * once. They are only ever read back under the conditions they were filled in:
 * another reader, another language or another adult setting gets nothing, and
 * a refresh that cannot reach the server leaves on screen what is on screen.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { defineComponent, h, ref } from 'vue'
import { mount, flushPromises } from '@vue/test-utils'

const mocks = vi.hoisted(() => ({
  apiGet: vi.fn(),
  checkAvailability: vi.fn(),
  getAvailability: vi.fn(),
  checkStatus: vi.fn(),
  profile: null,
  locale: 'fr',
}))

// Partial: the app's own i18n module, pulled in through useApi, needs createI18n.
vi.mock('vue-i18n', async importOriginal => ({
  ...(await importOriginal()),
  useI18n: () => ({ t: key => key, locale: ref(mocks.locale) }),
}))
vi.mock('@/composables/useApi', () => ({ useApi: () => ({ apiGet: mocks.apiGet }) }))
vi.mock('@/composables/portal/useAvailability', () => ({
  useAvailability: () => ({
    checkAvailability: mocks.checkAvailability,
    getAvailability: mocks.getAvailability,
  }),
}))
vi.mock('@/composables/portal/useRequestStatus', () => ({
  useRequestStatus: () => ({ checkStatus: mocks.checkStatus, clearCache: vi.fn() }),
}))
vi.mock('@/composables/portal/usePortalAuth', () => ({
  usePortalAuth: () => ({ ui: ref({}), profile: ref(mocks.profile) }),
}))

import { usePortalHomeData } from '@/composables/portal/usePortalHomeData'
import { clearHomeCache, homeCacheKey } from '@/composables/portal/portalHomeCache'

const ALICE = { id: 1, hide_adult: true }
const BOB = { id: 2, hide_adult: true }

const row = title => ({ items: [{ id: 21, tmdb_id: 21, media_type: 'movie', title }] })

function mountHome() {
  let home
  const w = mount(
    defineComponent({
      setup() {
        home = usePortalHomeData()
        return () => h('div')
      },
    }),
  )
  return { w, home }
}

/** A full visit: mount, load everything, leave. */
async function visit() {
  const { w, home } = mountHome()
  await home.loadAllData()
  w.unmount()
  return home
}

describe('the home kept for the tab', () => {
  beforeEach(() => {
    clearHomeCache()
    vi.resetAllMocks()
    mocks.profile = ALICE
    mocks.locale = 'fr'
    mocks.apiGet.mockImplementation(async url =>
      url === '/api/portal/top20' ? row('Test Movie') : { items: [] },
    )
    mocks.getAvailability.mockReturnValue(null)
  })
  afterEach(() => vi.unstubAllGlobals())

  it('shows the rows of the last visit before the server answers again', async () => {
    await visit()

    // Coming back: the row is there from the first frame, with nothing awaited.
    const { w, home } = mountHome()
    expect(home.top20.value).toHaveLength(1)
    expect(home.top20.value[0].title).toBe('Test Movie')
    expect(home.answered.top20).toBe(true)
    w.unmount()
  })

  it('starts from nothing on a first visit', () => {
    const { w, home } = mountHome()

    expect(home.top20.value).toEqual([])
    expect(home.answered.top20).toBeUndefined()
    w.unmount()
  })

  it('swaps in what the refresh brings', async () => {
    await visit()

    mocks.apiGet.mockImplementation(async url =>
      url === '/api/portal/top20' ? row('Other Movie') : { items: [] },
    )
    const { w, home } = mountHome()
    await home.loadAllData()

    expect(home.top20.value[0].title).toBe('Other Movie')
    w.unmount()
  })

  it('keeps on screen what a failed refresh could not replace', async () => {
    await visit()

    mocks.apiGet.mockRejectedValue(new Error('offline'))
    const { w, home } = mountHome()
    await home.loadAllData()

    expect(home.top20.value[0].title).toBe('Test Movie')
    w.unmount()
  })

  it('gives another reader nothing of the first one', async () => {
    await visit()

    // Proves the rows were there to be found: without this the test would
    // also pass on a home that keeps nothing at all.
    const same = mountHome()
    expect(same.home.top20.value).toHaveLength(1)
    same.w.unmount()

    mocks.profile = BOB
    const { w, home } = mountHome()

    expect(home.top20.value).toEqual([])
    w.unmount()
  })

  it('keeps nothing across a change of language', async () => {
    await visit()

    // Proves the rows were there to be found: without this the test would
    // also pass on a home that keeps nothing at all.
    const same = mountHome()
    expect(same.home.top20.value).toHaveLength(1)
    same.w.unmount()

    mocks.locale = 'en'
    const { w, home } = mountHome()

    expect(home.top20.value).toEqual([])
    w.unmount()
  })

  it('keeps nothing across a change of the adult setting', async () => {
    await visit()

    // Proves the rows were there to be found: without this the test would
    // also pass on a home that keeps nothing at all.
    const same = mountHome()
    expect(same.home.top20.value).toHaveLength(1)
    same.w.unmount()

    mocks.profile = { ...ALICE, hide_adult: false }
    const { w, home } = mountHome()

    expect(home.top20.value).toEqual([])
    w.unmount()
  })

  it('keeps nothing of a visit the reader cut short', async () => {
    // One row lands, the rest never do, and the reader leaves: a home kept row
    // by row would hand that single row back, half a home.
    let release
    const pending = new Promise(resolve => {
      release = () => resolve({ items: [] })
    })
    mocks.apiGet.mockImplementation(url =>
      url === '/api/portal/top20' ? Promise.resolve(row('Test Movie')) : pending,
    )
    const { w, home } = mountHome()
    home.loadAllData()
    await flushPromises()
    expect(home.top20.value).toHaveLength(1)
    w.unmount()

    const second = mountHome()
    expect(second.home.top20.value).toEqual([])
    second.w.unmount()
    release()
  })

  it('tells two readers apart, and two languages', () => {
    expect(homeCacheKey(ALICE, 'fr')).not.toBe(homeCacheKey(BOB, 'fr'))
    expect(homeCacheKey(ALICE, 'fr')).not.toBe(homeCacheKey(ALICE, 'en'))
    expect(homeCacheKey(ALICE, 'fr')).toBe(homeCacheKey({ ...ALICE }, 'fr'))
  })
})

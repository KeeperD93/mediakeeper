/**
 * Covers the sidebar badges: a call that does not answer clears its own
 * counter instead of leaving the number from before the outage, and the
 * per-tab cache is only believed while it can still be true.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'

const apiGet = vi.fn()
vi.mock('@/composables/useApi', () => ({ useApi: () => ({ apiGet }) }))
vi.mock('@/composables/useAuth', () => ({
  useAuth: () => ({ isAuthenticated: { value: true } }),
}))
vi.mock('vue-router', () => ({
  useRouter: () => ({ currentRoute: { value: { path: '/' } } }),
}))

const CACHE_KEY = 'mk_sidebar_counters'
const DUPLICATES = '/api/duplicates'
const SCAN_STATUS = '/api/watchlist/scan/status'
const SESSIONS = '/api/emby/sessions'
const IGNORED = '/api/duplicates/ignored'

const FAILED = Symbol('call that never answered')

function answerWith(answers) {
  apiGet.mockImplementation(url => {
    const answer = answers[url]
    if (answer === FAILED) return Promise.reject(new Error('http_502'))
    return Promise.resolve(answer ?? null)
  })
}

/** The counters live at module scope: re-import for a clean slate per test. */
async function freshCounters() {
  vi.resetModules()
  const { useSidebarCounters } = await import('@/composables/useSidebarCounters')
  return useSidebarCounters()
}

describe('useSidebarCounters', () => {
  beforeEach(() => {
    apiGet.mockReset()
    sessionStorage.clear()
    // The composable registers lifecycle hooks; driving it by hand outside a
    // component is deliberate here, and Vue warns about it on every call.
    vi.spyOn(console, 'warn').mockImplementation(() => {})
  })

  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('clears a counter whose call did not answer, instead of keeping the last number', async () => {
    sessionStorage.setItem(
      CACHE_KEY,
      JSON.stringify({ duplicates: 7, watchlistMissing: 4552, activeSessions: 2, at: Date.now() }),
    )
    answerWith({
      [DUPLICATES]: FAILED,
      [SCAN_STATUS]: FAILED,
      [SESSIONS]: FAILED,
      [IGNORED]: FAILED,
    })

    const { counters, fetchCounters } = await freshCounters()
    expect(counters.watchlistMissing).toBe(4552) // shown from the cache first

    await fetchCounters()

    expect(counters.watchlistMissing).toBe(0)
    expect(counters.duplicates).toBe(0)
    expect(counters.activeSessions).toBe(0)
  })

  it('shows the counts the server answers', async () => {
    answerWith({
      [DUPLICATES]: [
        { id: 'a', sources: ['1', '2'] },
        { id: 'b', sources: ['1', '2'] },
      ],
      [SCAN_STATUS]: { ready: true, total_missing: 12 },
      [SESSIONS]: [{ is_playing: true }, { is_paused: false, is_playing: false }],
      [IGNORED]: [{ key: 'a_2' }],
    })

    const { counters, fetchCounters } = await freshCounters()
    await fetchCounters()

    expect(counters.duplicates).toBe(1) // the ignored pair does not count
    expect(counters.watchlistMissing).toBe(12)
    expect(counters.activeSessions).toBe(1)
  })

  it('clears the duplicates badge when the ignored list is the call that failed', async () => {
    answerWith({
      [DUPLICATES]: [{ id: 'a', sources: ['1', '2'] }],
      [SCAN_STATUS]: { total_missing: 0 },
      [SESSIONS]: [],
      [IGNORED]: FAILED,
    })

    const { counters, fetchCounters } = await freshCounters()
    await fetchCounters()

    // Without the ignored list the count would be wrong: say nothing instead.
    expect(counters.duplicates).toBe(0)
  })

  it('ignores a cache older than its lifetime', async () => {
    sessionStorage.setItem(
      CACHE_KEY,
      JSON.stringify({
        duplicates: 7,
        watchlistMissing: 4552,
        activeSessions: 2,
        at: Date.now() - 10 * 60 * 1000,
      }),
    )
    answerWith({})

    const { counters } = await freshCounters()

    expect(counters.watchlistMissing).toBe(0)
    expect(counters.duplicates).toBe(0)
  })

  it('ignores a cache left by a version that did not date it', async () => {
    sessionStorage.setItem(CACHE_KEY, JSON.stringify({ watchlistMissing: 4552 }))
    answerWith({})

    const { counters } = await freshCounters()

    expect(counters.watchlistMissing).toBe(0)
  })

  it('dates what it stores, so the next page can judge it', async () => {
    answerWith({
      [DUPLICATES]: [],
      [SCAN_STATUS]: { total_missing: 3 },
      [SESSIONS]: [],
      [IGNORED]: [],
    })

    const { fetchCounters } = await freshCounters()
    await fetchCounters()

    const stored = JSON.parse(sessionStorage.getItem(CACHE_KEY))
    expect(stored.watchlistMissing).toBe(3)
    expect(typeof stored.at).toBe('number')
  })
})

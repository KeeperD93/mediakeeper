/**
 * A scan takes minutes, longer than a proxy lets one request last: the page asks for it, follows
 * it to its end, then shows what it found. Opened again in the middle, it goes on following it.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const api = vi.hoisted(() => ({ apiGet: vi.fn(), apiPost: vi.fn(), apiFetch: vi.fn() }))
const showToast = vi.hoisted(() => vi.fn())

vi.mock('@/composables/useApi', () => ({
  useApi: () => api,
  resolveApiError: (code, fallbackKey) => code || fallbackKey,
}))
vi.mock('@/composables/useToast', () => ({ useToast: () => ({ showToast }) }))
vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: k => k }) }))

const FOUND = { series: [{ tmdb_id: 1, seasons: [] }], scan_time: 2 }
const RUNNING = { running: true }
const ENDED = { running: false, error: null, finished_at: '2026-05-01T10:00:00Z' }

/** What the portal answers of the scan, one answer after the other; the last one stays. */
function statuses(...answers) {
  api.apiGet.mockImplementation(async url => {
    if (!url.endsWith('/status')) return FOUND
    const answer = answers.length > 1 ? answers.shift() : answers[0]
    if (answer instanceof Error) throw answer
    return answer
  })
}

const told = () => showToast.mock.calls.map(([text, type]) => [text, type])

describe('useWatchlist — a scan followed to its end', () => {
  let watchlist

  beforeEach(async () => {
    vi.useFakeTimers()
    vi.clearAllMocks()
    vi.spyOn(console, 'error').mockImplementation(() => {})
    api.apiPost.mockResolvedValue({ success: true })
    vi.resetModules()
    watchlist = (await import('@/composables/useWatchlist')).useWatchlist()
  })

  afterEach(() => {
    vi.useRealTimers()
    vi.restoreAllMocks()
  })

  it('shows what it found, however long it took', async () => {
    statuses(...Array(200).fill(RUNNING), ENDED)
    const shown = watchlist.refreshScan()

    await vi.advanceTimersByTimeAsync(60_000)
    expect(watchlist.loading.value).toBe(true)
    expect(told()).toEqual([])
    await vi.advanceTimersByTimeAsync(400_000)
    await shown

    expect(watchlist.data.value).toEqual(FOUND)
    expect(watchlist.loading.value).toBe(false)
    expect(told()).toEqual([['watchlist.scanDone', 'ok']])
  })

  it('follows the one somebody else asked for', async () => {
    api.apiPost.mockRejectedValue(new Error('scan_already_running'))
    statuses(RUNNING, ENDED)
    const shown = watchlist.refreshScan()
    await vi.advanceTimersByTimeAsync(5_000)
    await shown

    expect(told()).toEqual([['watchlist.scanDone', 'ok']])
  })

  it('goes on following it when the page is opened again', async () => {
    statuses(RUNNING, RUNNING, ENDED)
    const shown = watchlist.loadScan()
    await vi.advanceTimersByTimeAsync(10_000)
    await shown

    expect(api.apiPost).not.toHaveBeenCalled()
    expect(told()).toEqual([['watchlist.scanDone', 'ok']])
  })

  it('asks for nothing and says nothing when no scan is under way', async () => {
    statuses(ENDED)
    await watchlist.loadScan()

    expect(watchlist.data.value).toEqual(FOUND)
    expect(api.apiPost).not.toHaveBeenCalled()
    expect(told()).toEqual([])
  })

  it('bears a server that does not answer for a moment, not for good', async () => {
    const cut = new Error('http_502')
    statuses(RUNNING, cut, cut, cut, ENDED)
    let shown = watchlist.refreshScan()
    await vi.advanceTimersByTimeAsync(20_000)
    await shown
    expect(told()).toEqual([['watchlist.scanDone', 'ok']])

    showToast.mockClear()
    statuses(cut)
    shown = watchlist.refreshScan()
    await vi.advanceTimersByTimeAsync(60_000)
    await shown
    expect(told()).toEqual([['http_502', 'err']])
    expect(watchlist.loading.value).toBe(false)
  })

  it.each([
    [
      'the media server is out of reach',
      { running: false, error: 'emby_unreachable' },
      'emby_unreachable',
    ],
    [
      'the server started again in the middle',
      { running: false, error: null, finished_at: null },
      'watchlist.scanError',
    ],
  ])('says so when %s', async (_label, status, text) => {
    statuses(RUNNING, status)
    const shown = watchlist.refreshScan()
    await vi.advanceTimersByTimeAsync(5_000)
    await shown

    expect(told()).toEqual([[text, 'err']])
  })
})

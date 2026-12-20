/**
 * The release calendar when the media server does not answer.
 *
 * The route now refuses with a code instead of handing back a month missing the series
 * it could not read. What is pinned here: the month stays empty, the refusal is kept for
 * that month alone — a neighbour prefetched in the background must not speak for it —
 * and it is dropped as soon as the month answers or the cache is invalidated.
 */
import { describe, it, expect, beforeEach, vi } from 'vitest'

const h = vi.hoisted(() => ({ apiGet: vi.fn(), showToast: vi.fn() }))

vi.mock('@/composables/useApi', () => ({
  useApi: () => ({ apiGet: h.apiGet, apiFetch: vi.fn(), apiPost: vi.fn() }),
  resolveApiError: (code, fallbackKey) => code || fallbackKey,
}))
vi.mock('@/composables/useToast', () => ({
  useToast: () => ({ showToast: h.showToast }),
}))
vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: k => k }) }))

const { useWatchlist } = await import('@/composables/useWatchlist')

const OUTAGE = 'emby_unreachable'

describe('useWatchlist — the calendar of a month that could not be built', () => {
  let watchlist

  beforeEach(() => {
    h.apiGet.mockReset()
    watchlist = useWatchlist()
  })

  it('answers an empty month and keeps the refusal the server named', async () => {
    h.apiGet.mockRejectedValueOnce(new Error(OUTAGE))

    expect(await watchlist.getCalendar(2026, 5)).toEqual([])
    expect(watchlist.calendarError(2026, 5)).toBe(OUTAGE)
  })

  it('keeps the refusal to the month it was answered for', async () => {
    h.apiGet.mockRejectedValueOnce(new Error(OUTAGE))
    await watchlist.getCalendar(2026, 6)

    expect(watchlist.calendarError(2026, 6)).toBe(OUTAGE)
    expect(watchlist.calendarError(2026, 7)).toBe('')
  })

  it('drops the refusal once the month answers', async () => {
    h.apiGet.mockRejectedValueOnce(new Error(OUTAGE))
    await watchlist.getCalendar(2026, 8)
    h.apiGet.mockResolvedValueOnce([{ date: '2026-08-02', series_name: 'Test Series' }])
    const items = await watchlist.getCalendar(2026, 8)

    expect(items).toHaveLength(1)
    expect(watchlist.calendarError(2026, 8)).toBe('')
  })

  it('names the refusal even when the server sent no code', async () => {
    h.apiGet.mockRejectedValueOnce(new Error(''))
    await watchlist.getCalendar(2026, 9)

    expect(watchlist.calendarError(2026, 9)).toBe('unknown')
  })
})

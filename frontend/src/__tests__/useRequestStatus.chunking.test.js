/**
 * Chunking contract on ``useRequestStatus``.
 *
 * The backend caps batch-status at BATCH_STATUS_MAX_IDS (100) titles
 * and 422s past it. A large view (multi-carousel home, infinite scroll,
 * cold cache) used to POST every id at once and silently lose all
 * "already requested" badges for the batch. ``checkStatus`` now splits
 * into capped chunks run in parallel, and a single chunk failure no
 * longer wipes the badges the other chunks resolved.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'

const apiPost = vi.fn()
vi.mock('@/composables/useApi', () => ({
  useApi: () => ({ apiPost }),
}))

import { useRequestStatus } from '@/composables/portal/useRequestStatus'

const movie = tmdb_id => ({ media_type: 'movie', tmdb_id })
const items = n => Array.from({ length: n }, (_, i) => movie(i + 1))

describe('useRequestStatus — chunking', () => {
  beforeEach(() => {
    apiPost.mockReset()
    apiPost.mockResolvedValue({ results: {} })
    useRequestStatus().clearCache()
  })

  it('splits more than 100 ids into capped parallel chunks', async () => {
    await useRequestStatus().checkStatus(items(150))

    expect(apiPost).toHaveBeenCalledTimes(2)
    const sizes = apiPost.mock.calls.map(c => c[1].items.length)
    expect(Math.max(...sizes)).toBeLessThanOrEqual(100)
    expect(sizes.reduce((a, b) => a + b, 0)).toBe(150)
  })

  it('sends a single chunk for 100 or fewer ids', async () => {
    await useRequestStatus().checkStatus(items(100))
    expect(apiPost).toHaveBeenCalledTimes(1)
    expect(apiPost.mock.calls[0][1].items).toHaveLength(100)
  })

  it('merges results from every chunk into the cache', async () => {
    apiPost.mockImplementation((_url, body) =>
      Promise.resolve({
        results: { [`movie:${body.items[0].tmdb_id}`]: { status: 'pending', requested_at: 'x' } },
      }),
    )
    const { checkStatus, getStatus } = useRequestStatus()
    await checkStatus(items(150))

    expect(getStatus(movie(1))?.status).toBe('pending') // first id of chunk 1
    expect(getStatus(movie(101))?.status).toBe('pending') // first id of chunk 2
  })

  it('keeps badges from successful chunks when one chunk fails', async () => {
    apiPost.mockImplementation((_url, body) =>
      body.items.some(one => one.tmdb_id === 101)
        ? Promise.reject(new Error('boom'))
        : Promise.resolve({ results: { 'movie:1': { status: 'approved', requested_at: 'x' } } }),
    )
    const { checkStatus, getStatus } = useRequestStatus()
    await checkStatus(items(150))

    expect(getStatus(movie(1))?.status).toBe('approved') // successful chunk survived the failure
    expect(getStatus(movie(101))).toBeNull() // failed chunk's ids left unstamped to retry
  })
})

describe('useRequestStatus — markRequested', () => {
  beforeEach(() => {
    useRequestStatus().clearCache()
  })

  it("flags the viewer's own request instead of writing a name", () => {
    const { markRequested, getStatus } = useRequestStatus()
    markRequested(movie(12345), { request_id: 7 })
    const entry = getStatus(movie(12345))
    expect(entry.requested_by_self).toBe(true)
    expect(entry.requested_by).toBeUndefined()
  })
})

describe('useRequestStatus — a movie and a series of one number', () => {
  const MOVIE = movie(12345)
  const SERIES = { media_type: 'tv', tmdb_id: 12345 }
  beforeEach(() => {
    apiPost.mockReset()
    useRequestStatus().clearCache()
  })

  it('asks for both, and tells each its own status', async () => {
    apiPost.mockResolvedValue({
      results: { 'movie:12345': { status: 'pending', requested_at: 'x' } },
    })
    const { checkStatus, getStatus } = useRequestStatus()
    // The page of a title names its number `id`, as TMDB does.
    await checkStatus([MOVIE, { media_type: 'tv', id: '12345' }])

    expect(apiPost).toHaveBeenCalledExactlyOnceWith('/api/portal/requests/batch-status', {
      items: [MOVIE, SERIES],
    })
    expect(getStatus(MOVIE)?.status).toBe('pending')
    expect(getStatus(SERIES)).toBeNull()
  })

  it('marks, changes and forgets the one it is told of', () => {
    const { getStatus, markRequested, markStatus, invalidate } = useRequestStatus()
    markRequested(SERIES)
    expect([getStatus(MOVIE), getStatus(SERIES)?.status]).toEqual([null, 'pending'])
    markStatus(MOVIE, 'rejected')
    expect(getStatus(SERIES)?.status).toBe('pending')
    invalidate(SERIES)
    expect([getStatus(MOVIE)?.status, getStatus(SERIES)]).toEqual(['rejected', null])
  })

  it('says nothing of a title not there yet', () => {
    expect(useRequestStatus().getStatus(null)).toBeNull()
    expect(useRequestStatus().getStatus(undefined)).toBeNull()
  })
})

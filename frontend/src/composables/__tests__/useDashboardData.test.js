/**
 * Numbers of the dashboard. One the server did not give is no zero, and is asked for again
 * the next time; a zero it gives is one.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const apiGet = vi.hoisted(() => vi.fn())
vi.mock('@/composables/useApi', () => ({ useApi: () => ({ apiGet }) }))
vi.mock('@/composables/useToast', () => ({ useToast: () => ({ showToast: vi.fn() }) }))
vi.mock('vue-i18n', async importOriginal => ({
  ...(await importOriginal()),
  useI18n: () => ({ t: (key, named) => (named ? `${key} ${JSON.stringify(named)}` : key) }),
}))

/** The dashboard as a page that has just been loaded opens it. */
async function dashboard() {
  vi.resetModules()
  return (await import('@/composables/useDashboardData')).useDashboardData()
}

beforeEach(() => {
  apiGet.mockReset()
  sessionStorage.clear()
})
afterEach(() => vi.useRealTimers())

describe('the duplicates of the dashboard', () => {
  it.each([
    ['fails', () => Promise.reject(new Error('500'))],
    ['has nothing to say', () => Promise.resolve(null)],
    ['answers without the number', () => Promise.resolve({ count: null })],
  ])('stay unknown when the server %s, then are asked again', async (_, failure) => {
    apiGet.mockImplementationOnce(failure).mockResolvedValue({ count: 3 })
    const { duplicatesCount, loadDuplicates } = await dashboard()
    expect(duplicatesCount.value).toBeNull()

    await loadDuplicates()
    expect(duplicatesCount.value).toBe('—')
    expect((await dashboard()).duplicatesCount.value).toBeNull()

    await loadDuplicates()
    expect(duplicatesCount.value).toBe('3')
  })

  it.each([0, 12])('are the %i the server counts, asked once', async count => {
    apiGet.mockResolvedValue({ count })
    const first = await dashboard()
    await first.loadDuplicates()
    const second = await dashboard()
    await second.loadDuplicates()

    expect([first.duplicatesCount.value, second.duplicatesCount.value]).toEqual([
      String(count),
      String(count),
    ])
    expect(apiGet).toHaveBeenCalledOnce()
  })
})

it('the 0 an earlier version kept in the tab is not trusted', async () => {
  sessionStorage.setItem('mk_duplicates_cache', JSON.stringify({ loaded: true, count: '0' }))
  apiGet.mockResolvedValue({ count: 12 })
  const { duplicatesCount, loadDuplicates } = await dashboard()

  await loadDuplicates()

  expect(duplicatesCount.value).toBe('12')
})

it.each([
  ['fails', () => Promise.reject(new Error('500'))],
  ['has nothing to say', () => Promise.resolve(null)],
])('the other figures are waited for, then unknown when the server %s', async (_, failure) => {
  apiGet.mockImplementation(failure)
  const { mediaStats, watchlistLabel, loadMediaStats, loadWatchlist } = await dashboard()
  const shown = () => [
    mediaStats.plays,
    mediaStats.duration,
    mediaStats.storage,
    watchlistLabel.value,
  ]
  expect(shown()).toEqual([null, null, null, null])

  await Promise.all([loadMediaStats(), loadWatchlist()])
  expect(shown()).toEqual(['—', '—', '—', '—'])
})

it('a figure already shown survives a turn without an answer', async () => {
  apiGet.mockResolvedValueOnce({ total_plays: 7 })
  const { mediaStats, loadMediaStats } = await dashboard()
  await loadMediaStats()
  apiGet.mockRejectedValue(new Error('500'))
  await loadMediaStats()
  expect(mediaStats.plays).toBe('7')
})

describe('the last scan of the watchlist', () => {
  it.each([
    [20, 'dashboard.justNow'],
    [59 * 60, 'dashboard.minutesAgo {"min":59}'],
    [3 * 3600 + 5, 'dashboard.hoursAgo {"h":3}'],
  ])('%i seconds ago is said in the language of the reader', async (seconds, said) => {
    vi.useFakeTimers({ now: Date.UTC(2026, 0, 2, 12) })
    const finished_at = new Date(Date.now() - seconds * 1000).toISOString()
    apiGet.mockResolvedValue({ ready: true, total_missing: 1, finished_at })
    const { watchlistScanAgo, loadWatchlist } = await dashboard()

    await loadWatchlist()

    expect(watchlistScanAgo.value).toBe(said)
  })
})

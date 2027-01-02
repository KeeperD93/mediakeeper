/** An episode is shown as ignored when the server kept it, and only then. */
import { beforeEach, describe, expect, it, vi } from 'vitest'

const api = vi.hoisted(() => ({ apiGet: vi.fn(), apiPost: vi.fn(), apiFetch: vi.fn() }))
const showToast = vi.hoisted(() => vi.fn())

vi.mock('@/composables/useApi', () => ({
  useApi: () => api,
  resolveApiError: (code, fallbackKey) => code || fallbackKey,
}))
vi.mock('@/composables/useToast', () => ({ useToast: () => ({ showToast }) }))
vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: k => k }) }))

const told = () => showToast.mock.calls.map(([text, type]) => [text, type])

describe('useWatchlist — episodes ignored', () => {
  let watchlist

  beforeEach(async () => {
    vi.clearAllMocks()
    vi.spyOn(console, 'error').mockImplementation(() => {})
    api.apiPost.mockResolvedValue({ success: true })
    vi.resetModules()
    watchlist = (await import('@/composables/useWatchlist')).useWatchlist()
    await watchlist.ignoreEpisode('1_s1_e1')
    showToast.mockClear()
  })

  it('takes back what the server did not keep, and says so', async () => {
    api.apiPost.mockRejectedValue(new Error())
    await watchlist.ignoreEpisode('1_s1_e2')
    await watchlist.ignoreMultiple(['1_s1_e1', '1_s1_e3'])

    expect(watchlist.ignored.value).toEqual(['1_s1_e1'])
    expect(told()).toEqual(Array(2).fill(['common.apiError.saveFailed', 'err']))
  })

  it('keeps what the server kept', async () => {
    await watchlist.ignoreMultiple(['1_s1_e1', '1_s1_e3'])

    expect(watchlist.ignored.value).toEqual(['1_s1_e1', '1_s1_e3'])
    expect(told()).toEqual([['watchlist.ignoredCount', 'ok']])
  })

  it('leaves an episode ignored when it could not be restored', async () => {
    api.apiPost.mockRejectedValue(new Error())
    await watchlist.restoreKeys(['1_s1_e1'])

    expect(watchlist.ignored.value).toEqual(['1_s1_e1'])
    expect(told()).toEqual([['common.apiError.saveFailed', 'err']])
  })
})

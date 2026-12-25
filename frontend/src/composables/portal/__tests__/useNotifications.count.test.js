/** The call every open page makes every 30 seconds: the bell's badge and the trophies to show. */
import { describe, expect, it, vi } from 'vitest'

const apiGet = vi.hoisted(() => vi.fn())
vi.mock('@/composables/useApi', () => ({ useApi: () => ({ apiGet, apiPost: vi.fn() }) }))

import { useNotifications } from '@/composables/portal/useNotifications'

describe('useNotifications, the count', () => {
  it('says both, and keeps what it knew when the server does not answer', async () => {
    const { unread, unlocks, fetchCount } = useNotifications()
    apiGet.mockResolvedValue({ unread: 3, unlocks: 2 })
    await fetchCount()
    expect([unread.value, unlocks.value]).toEqual([3, 2])

    apiGet.mockRejectedValue(new Error('down'))
    await fetchCount()
    expect([unread.value, unlocks.value]).toEqual([3, 2])

    // A server of the version before: no trophy to show.
    apiGet.mockResolvedValue({ unread: 1 })
    await fetchCount()
    expect([unread.value, unlocks.value]).toEqual([1, 0])
  })
})

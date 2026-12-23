import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const fetchApiResponse = vi.hoisted(() => vi.fn())
vi.mock('@/composables/useApi', () => ({
  fetchApiResponse,
  useApi: () => ({ apiPut: vi.fn(), loading: { value: false }, error: { value: null } }),
}))

import { usePortalAuth } from '@/composables/portal/usePortalAuth'
import { useReturnVisit } from '@/composables/portal/useReturnVisit'

const MINUTE = 60_000
const answer = (status, body) => ({ ok: status < 400, status, json: async () => body })
const page = { template: '<div />', setup: () => useReturnVisit() }

let visibility
let wrapper

async function comeBack({ after }) {
  visibility = 'hidden'
  document.dispatchEvent(new Event('visibilitychange'))
  vi.advanceTimersByTime(after)
  visibility = 'visible'
  document.dispatchEvent(new Event('visibilitychange'))
  await flushPromises()
}

describe('useReturnVisit', () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['Date'] })
    vi.spyOn(document, 'visibilityState', 'get').mockImplementation(() => visibility)
    fetchApiResponse.mockReset()
    fetchApiResponse.mockResolvedValue(answer(200, { profile: { xp: 12 } }))
    usePortalAuth().setPortalAuth({ xp: 10 })
    wrapper = mount(page)
  })
  afterEach(() => {
    wrapper.unmount()
    vi.restoreAllMocks()
    vi.useRealTimers()
  })

  it('reads the account again after more than five minutes', async () => {
    await comeBack({ after: 4 * MINUTE })
    expect(fetchApiResponse).not.toHaveBeenCalled()

    await comeBack({ after: 2 * MINUTE })
    expect(fetchApiResponse.mock.calls.map(([url]) => url)).toEqual(['/api/portal/auth/me'])
    expect(usePortalAuth().profile.value.xp).toBe(12)

    // Known afresh: the next return is not a visit yet.
    await comeBack({ after: MINUTE })
    expect(fetchApiResponse).toHaveBeenCalledTimes(1)
  })

  it.each([
    ['is busy', () => fetchApiResponse.mockResolvedValueOnce(answer(503, null))],
    ['does not answer', () => fetchApiResponse.mockRejectedValueOnce(new Error('offline'))],
  ])('keeps the account on screen when the server %s, and asks again', async (_, happens) => {
    happens()
    await comeBack({ after: 6 * MINUTE })
    expect(usePortalAuth().profile.value.xp).toBe(10)

    await comeBack({ after: 0 })
    expect(usePortalAuth().profile.value.xp).toBe(12)
  })

  it('stops with the portal', async () => {
    wrapper.unmount()
    await comeBack({ after: 6 * MINUTE })
    expect(fetchApiResponse).not.toHaveBeenCalled()
  })
})

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const { fetchApiResponse, replace } = vi.hoisted(() => ({
  fetchApiResponse: vi.fn(),
  replace: vi.fn(),
}))
vi.mock('@/composables/useApi', () => ({
  fetchApiResponse,
  useApi: () => ({ loading: {}, error: {} }),
}))
vi.mock('vue-router', () => ({ useRouter: () => ({ replace }) }))
vi.mock('vue-i18n', async original => ({
  ...(await original()),
  useI18n: () => ({ t: key => key }),
}))

import PortalMaintenance from '@/views/portal/PortalMaintenance.vue'
import { useMaintenance } from '@/composables/portal/useMaintenance'
import { usePortalAuth } from '@/composables/portal/usePortalAuth'

const says = body => ({ ok: true, json: async () => body })
const CLOSED = says({ enabled: true, text: 'Back at noon' })
const ME = '/api/portal/auth/me'
const visits = () => fetchApiResponse.mock.calls.filter(([url]) => url === ME).length
let wrapper

async function show() {
  wrapper = mount(PortalMaintenance)
  await flushPromises()
}
async function wait(ms) {
  await vi.advanceTimersByTimeAsync(ms)
  await flushPromises()
}

describe('PortalMaintenance', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    fetchApiResponse.mockReset().mockResolvedValue(CLOSED)
    replace.mockReset()
    useMaintenance().refresh()
    usePortalAuth().clearPortalAuth()
  })
  afterEach(() => {
    wrapper.unmount()
    vi.useRealTimers()
  })

  it('says why, and goes back to the portal once it opens again', async () => {
    await show()
    expect(wrapper.find('.pmaint-text').text()).toBe('Back at noon')
    await wait(30_000)
    expect(replace).not.toHaveBeenCalled()

    fetchApiResponse.mockResolvedValue(says({ enabled: false, text: '' }))
    await wait(30_000)
    expect(replace.mock.calls).toEqual([['/portal']])
  })

  it('does not take a server that does not answer for an open portal', async () => {
    fetchApiResponse.mockRejectedValue(new Error('offline'))
    await show()
    await wait(30_000)
    fetchApiResponse.mockResolvedValue({ ok: false, status: 429 })
    await wait(30_000)
    expect(replace).not.toHaveBeenCalled()
    expect(wrapper.find('.pmaint-text').text()).toBe('portal.maintenance.defaultText')
  })

  it('keeps the session of a member who waits, and asks nothing for a visitor', async () => {
    await show()
    await wait(600_000)
    expect(visits()).toBe(0)

    const alice = { profile: { id: 1 } }
    fetchApiResponse.mockImplementation(async url => (url === ME ? says(alice) : CLOSED))
    usePortalAuth().setPortalAuth(alice.profile)
    await wait(270_000)
    expect(visits()).toBe(0)
    await wait(60_000)
    expect(visits()).toBe(1)
    await wait(600_000)
    expect(visits()).toBe(2)
    expect(replace).not.toHaveBeenCalled()
  })

  it('stops asking once left', async () => {
    await show()
    wrapper.unmount()
    const asked = fetchApiResponse.mock.calls.length
    await wait(120_000)
    expect(fetchApiResponse).toHaveBeenCalledTimes(asked)
  })
})

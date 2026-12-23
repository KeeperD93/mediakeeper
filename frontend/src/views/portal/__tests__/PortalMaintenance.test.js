import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const { fetchApiResponse, replace } = vi.hoisted(() => ({
  fetchApiResponse: vi.fn(),
  replace: vi.fn(),
}))
vi.mock('@/composables/useApi', () => ({ fetchApiResponse }))
vi.mock('vue-router', () => ({ useRouter: () => ({ replace }) }))
vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: key => key }) }))

import PortalMaintenance from '@/views/portal/PortalMaintenance.vue'
import { useMaintenance } from '@/composables/portal/useMaintenance'

const says = body => ({ ok: true, json: async () => body })
const CLOSED = says({ enabled: true, text: 'Back at noon' })
let wrapper

async function show() {
  wrapper = mount(PortalMaintenance)
  await flushPromises()
}
async function wait(ms) {
  vi.advanceTimersByTime(ms)
  await flushPromises()
}

describe('PortalMaintenance', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    fetchApiResponse.mockReset().mockResolvedValue(CLOSED)
    replace.mockReset()
    useMaintenance().refresh()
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

  it('stops asking once left', async () => {
    await show()
    wrapper.unmount()
    const asked = fetchApiResponse.mock.calls.length
    await wait(120_000)
    expect(fetchApiResponse).toHaveBeenCalledTimes(asked)
  })
})

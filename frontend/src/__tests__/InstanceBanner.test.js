/**
 * The administration says at the top of every page that it is a test instance,
 * and shows nothing on the real one or when the role is not known.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const apiGet = vi.hoisted(() => vi.fn())
vi.mock('@/composables/useApi', () => ({ useApi: () => ({ apiGet }) }))

import InstanceBanner from '@/components/layout/InstanceBanner.vue'

async function shown() {
  const wrapper = mount(InstanceBanner, {
    global: { mocks: { $t: (key, named) => `${key} ${named?.role ?? ''}` } },
  })
  await flushPromises()
  const banner = wrapper.find('[role="note"]')
  return banner.exists() ? banner.text() : null
}

describe('InstanceBanner', () => {
  // In braces: a function handed back would be run as the clean-up.
  beforeEach(() => {
    apiGet.mockReset()
  })

  it('names the role of a test instance', async () => {
    apiGet.mockResolvedValue({ role: 'preprod', production: false })
    expect(await shown()).toContain('instanceBanner.title preprod')
    expect(apiGet).toHaveBeenCalledWith('/api/system/instance')
  })

  it('stays away on the real one', async () => {
    apiGet.mockResolvedValue({ role: 'production', production: true })
    expect(await shown()).toBeNull()
  })

  it('stays away when the role cannot be read', async () => {
    const consoleError = vi.spyOn(console, 'error').mockImplementation(() => {})
    apiGet.mockRejectedValue(new Error('server_error'))
    expect(await shown()).toBeNull()
    expect(consoleError).toHaveBeenCalled()
    consoleError.mockRestore()
  })
})

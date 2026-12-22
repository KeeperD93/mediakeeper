/** The settings page: what a refused username shows, and in which field. */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, shallowMount } from '@vue/test-utils'
import { ref } from 'vue'

const h = vi.hoisted(() => ({ apiGet: vi.fn(), apiPut: vi.fn(), showToast: vi.fn() }))

vi.mock('vue-i18n', async importOriginal => ({
  ...(await importOriginal()),
  useI18n: () => ({ locale: ref('fr'), t: key => key, te: () => true }),
}))
vi.mock('vue-router', async importOriginal => ({
  ...(await importOriginal()),
  useRoute: () => ({ hash: '', query: {} }),
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
}))
vi.mock('@/composables/useApi', () => ({
  fetchApiResponse: vi.fn(),
  useApi: () => ({
    apiGet: h.apiGet,
    apiPut: h.apiPut,
    apiPost: vi.fn(),
    apiDelete: vi.fn(),
    apiFetch: vi.fn(),
    loading: { value: false },
    error: { value: null },
  }),
}))
vi.mock('@/composables/useToast', () => ({ useToast: () => ({ showToast: h.showToast }) }))

import { usePortalAuth } from '@/composables/portal/usePortalAuth'
import SettingsTabIdentity from '@/components/portal/settings/SettingsTabIdentity.vue'
import PortalSettings from '../PortalSettings.vue'

const ALICE = { id: 1, display_name: 'Alice', bio: '', avatar_url: '/emby/alice', level: 1 }

async function open() {
  const wrapper = shallowMount(PortalSettings)
  await flushPromises()
  return { wrapper, identity: () => wrapper.findComponent(SettingsTabIdentity) }
}

beforeEach(() => {
  vi.clearAllMocks()
  h.apiGet.mockResolvedValue({})
  usePortalAuth().setPortalAuth(ALICE, 3, { feedback_enabled: true }, { enabled: true })
})

describe('PortalSettings.vue, refused username', () => {
  it('says why beside the field, an emptied one included', async () => {
    h.apiPut.mockRejectedValue(new Error('display_name_invalid'))
    const { wrapper, identity } = await open()

    identity().vm.$emit('update-field', 'display_name', '')
    await flushPromises()
    await wrapper.find('.pt-settings-btn--primary').trigger('click')
    await flushPromises()

    expect(h.apiPut).toHaveBeenCalledWith('/api/portal/profiles/me', { display_name: '' })
    expect(h.showToast).toHaveBeenCalledWith('portal.settings.identity.usernameInvalid', 'err')
    expect(identity().props('usernameCheck')).toMatchObject({ pending: false, reason: 'invalid' })
  })
})

/** The settings page: a refused username, and a new photo that leaves the rest alone. */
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

describe('PortalSettings.vue, new photo', () => {
  it('keeps the news count, the instance options, the Privacy tab and what is typed', async () => {
    const { wrapper, identity } = await open()
    const auth = usePortalAuth()
    const before = { ui: { ...auth.ui.value }, gdpr: { ...auth.gdpr.value } }

    identity().vm.$emit('update-field', 'bio', 'Not saved yet')
    identity().vm.$emit('avatar-changed', { avatar_url: '/a.png', avatar_custom_path: 'a.png' })
    await flushPromises()

    expect(auth.profile.value).toMatchObject({ avatar_url: '/a.png', avatar_is_custom: true })
    expect(auth.unreadNewsCount.value).toBe(3)
    expect(auth.ui.value).toEqual(before.ui)
    expect(auth.gdpr.value).toEqual(before.gdpr)
    expect(wrapper.text()).toContain('portal.settings.tabs.privacy')
    expect(identity().props('form').bio).toBe('Not saved yet')
  })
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

describe('PortalSettings.vue, username being checked', () => {
  it('waits for the verdict before it can be saved: a saved one is locked for months', async () => {
    vi.useFakeTimers()
    try {
      const { wrapper, identity } = await open()
      const save = () => wrapper.find('.pt-settings-btn--primary').element.disabled
      h.apiGet.mockResolvedValue({ available: true, reason: 'free', exposes_sign_in_name: true })

      identity().vm.$emit('update-field', 'display_name', 'alice')
      await flushPromises()
      expect(save()).toBe(true)

      await vi.advanceTimersByTimeAsync(2_000)
      expect(identity().props('usernameCheck')).toMatchObject({ exposesSignInName: true })
      expect(save()).toBe(false)

      // Without an answer, the server judges when it saves.
      h.apiGet.mockRejectedValue(new Error('offline'))
      identity().vm.$emit('update-field', 'display_name', 'Bruno')
      await vi.advanceTimersByTimeAsync(2_000)
      expect(save()).toBe(false)
    } finally {
      vi.useRealTimers()
    }
  })
})

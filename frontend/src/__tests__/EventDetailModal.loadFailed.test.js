/** An event whose address still circulates, once deleted or closed to this member. */
import { describe, it, expect, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { ref } from 'vue'

const mocks = vi.hoisted(() => ({ getOne: vi.fn(), showToast: vi.fn() }))
vi.mock('@/composables/useConfirm', () => ({ useConfirm: () => vi.fn() }))
vi.mock('@/composables/useToast', () => ({ useToast: () => ({ showToast: mocks.showToast }) }))
vi.mock('vue-router', () => ({ useRouter: () => ({ resolve: vi.fn() }) }))
vi.mock('@/composables/portal/useRooms', () => ({
  useRooms: () => ({ getOne: mocks.getOne, respond: vi.fn(), cancel: vi.fn() }),
}))
vi.mock('@/composables/portal/usePortalAuth', () => ({
  usePortalAuth: () => ({ profile: ref({ user_id: 12345 }) }),
}))

import { RATE_LIMITED_NOTIFIED } from '@/composables/apiClient'
import i18n from '@/i18n'
import EventDetailModal from '@/components/portal/EventDetailModal.vue'

describe('EventDetailModal, an event that cannot be opened', () => {
  it.each([
    ['not_found', [['Cet événement ne peut pas être ouvert.', 'warn']]],
    ['forbidden', [['Cet événement ne peut pas être ouvert.', 'warn']]],
    [RATE_LIMITED_NOTIFIED, []],
  ])('closes on %s instead of loading for ever', async (code, toasts) => {
    i18n.global.locale.value = 'fr'
    mocks.showToast.mockClear()
    vi.spyOn(console, 'error').mockImplementation(() => {})
    mocks.getOne.mockRejectedValue(new Error(code))

    const wrapper = mount(EventDetailModal, {
      props: { eventId: 3 },
      global: { plugins: [i18n] },
    })
    await flushPromises()

    expect(mocks.showToast.mock.calls).toEqual(toasts)
    expect(wrapper.emitted('close')).toHaveLength(1)
    wrapper.unmount()
  })
})

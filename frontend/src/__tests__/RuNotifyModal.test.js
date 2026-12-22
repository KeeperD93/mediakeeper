/**
 * Writing to a member: the form says, where the title is typed, that a locked screen shows
 * it, to the eye and to a screen reader.
 */
import { afterEach, describe, expect, it, vi } from 'vitest'
import { enableAutoUnmount, mount } from '@vue/test-utils'

vi.mock('@/composables/portal/usePortalAdminUsers', () => ({
  usePortalAdminUsers: () => ({ notifyUser: vi.fn() }),
}))

import i18n from '@/i18n'
import RuNotifyModal from '@/components/portal/admin/users/RuNotifyModal.vue'

enableAutoUnmount(afterEach)

describe('RuNotifyModal', () => {
  it.each([
    ['fr', 'écran verrouillé'],
    ['en', 'locked screen'],
  ])('says a locked screen shows the title, in %s', (language, words) => {
    i18n.global.locale.value = language
    const wrapper = mount(RuNotifyModal, {
      props: { open: true, user: { id: 7, display_name: 'Alice' } },
      global: {
        plugins: [i18n],
        mocks: { $t: i18n.global.t },
        stubs: { teleport: true, transition: false },
      },
    })

    const hint = wrapper.get('input[type="text"]').attributes('aria-describedby')
    expect(wrapper.get(`[id="${hint}"]`).text()).toContain(words)
  })
})

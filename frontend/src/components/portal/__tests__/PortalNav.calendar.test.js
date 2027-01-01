/**
 * The calendar of a phone, opened from the avatar's menu: its line leaves with the menu and
 * its own button is hidden, so the keyboard goes back to the avatar.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { ref } from 'vue'

import PortalNav from '@/components/portal/PortalNav.vue'

vi.mock('vue-router', () => ({
  useRouter: () => ({ push: vi.fn(), currentRoute: ref({ fullPath: '/portal' }) }),
}))
vi.mock('vue-i18n', async importOriginal => ({
  ...(await importOriginal()),
  useI18n: () => ({ t: key => key }),
}))
vi.mock('@/composables/useSignOut', () => ({ useSignOut: () => ({ signOut: vi.fn() }) }))
vi.mock('@/composables/portal/usePortalAuth', () => ({
  usePortalAuth: () => ({ ui: ref({}), profile: ref({ user_id: 1 }) }),
}))
vi.mock('@/composables/portal/useAppInstall', () => ({
  useAppInstall: () => ({ way: ref(null), steps: ref([]), install: vi.fn() }),
}))
vi.mock('@/composables/portal/useRooms', () => ({
  useRooms: () => ({
    events: ref([
      { id: 1, title: 'Test Movie Night', status: 'scheduled', scheduled_at: '2026-01-01T20:00Z' },
    ]),
    loading: ref(false),
    fetchAll: vi.fn(),
  }),
}))

let wrapper
const avatar = () => wrapper.get('.pt-avatar-trigger').element

beforeEach(async () => {
  wrapper = mount(PortalNav, {
    props: { profile: { display_name: 'Alice' } },
    attachTo: document.body,
    global: {
      stubs: {
        NotificationBell: true,
        PortalSearchBox: true,
        MkAvatar: true,
        DonationOverlay: true,
        FeedbackModal: true,
        PortalInstallSteps: true,
        EventDetailModal: true,
      },
    },
  })
  // Hidden on a phone, it takes no focus.
  vi.spyOn(wrapper.get('.pt-cal-trigger').element, 'focus').mockImplementation(() => {})
  await wrapper.get('.pt-avatar-trigger').trigger('click')
  const line = wrapper
    .findAll('.pt-avatar-pop-item')
    .find(item => item.text() === 'portal.avatar.calendar')
  line.element.focus()
  await line.trigger('click')
  await flushPromises()
  expect(document.activeElement).toBe(wrapper.get('.pt-cal-popup').element)
})
afterEach(() => {
  wrapper.unmount()
  vi.restoreAllMocks()
})

describe('PortalNav.vue, the calendar opened from the avatar menu', () => {
  it('gives the keyboard back to the avatar once closed', async () => {
    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
    await flushPromises()

    expect(wrapper.find('.pt-cal-popup').exists()).toBe(false)
    expect(document.activeElement).toBe(avatar())
  })

  it('gives it back too after an event opened from the list', async () => {
    await wrapper.get('.pt-cal-item').trigger('click')
    await flushPromises()
    avatar().blur()

    wrapper.getComponent({ name: 'EventDetailModal' }).vm.$emit('close')
    await flushPromises()

    expect(document.activeElement).toBe(avatar())
  })
})

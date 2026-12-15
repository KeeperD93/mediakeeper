/**
 * ChatPanel — authors: an admin keeps the pseudo, with the staff badge on its
 * right; a member's pseudo stands alone.
 */
import { describe, it, expect, vi, afterEach } from 'vitest'
import { ref } from 'vue'
import { mount, flushPromises } from '@vue/test-utils'

const chat = vi.hoisted(() => ({}))
vi.mock('@/composables/portal/usePortalChat', () => ({ usePortalChat: () => chat }))
vi.mock('@/composables/portal/usePortalAuth', () => ({
  usePortalAuth: () => ({ profile: ref({ user_id: 9 }) }),
}))

import ChatPanel from '@/components/portal/ChatPanel.vue'

let wrapper

describe('ChatPanel authors', () => {
  afterEach(() => wrapper?.unmount())

  it('shows an admin pseudo with the staff badge and a member pseudo alone', async () => {
    Object.assign(chat, {
      rooms: ref([{ id: 1, name: 'Lounge' }]),
      messages: ref([
        { id: 1, room_id: 1, user_id: 2, user_name: 'Alice', badge: 'admin', content: 'Hi' },
        { id: 2, room_id: 1, user_id: 3, user_name: 'Bob', badge: null, content: 'Hello' },
      ]),
      currentRoomId: ref(1),
      fetchAllMessages: vi.fn(async () => true),
      sendMessage: vi.fn(),
      deleteMessage: vi.fn(),
      reportMessage: vi.fn(),
      setPanelOpen: vi.fn(),
    })
    wrapper = mount(ChatPanel)
    await flushPromises()

    const [admin, member] = wrapper.findAll('.pt-chat-pseudo')
    expect(admin.text()).toBe('Alice')
    expect(admin.find('.mk-staff-badge').attributes('aria-label')).toBe('common.administrator')
    expect(member.text()).toBe('Bob')
    expect(member.find('.mk-staff-badge').exists()).toBe(false)
  })
})

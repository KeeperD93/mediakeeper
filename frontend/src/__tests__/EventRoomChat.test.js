/** The chat of the cinema room: whose name a message goes by, the moment it is sent. */
import { afterEach, beforeEach, describe, it, expect, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { ref } from 'vue'

const rooms = vi.hoisted(() => ({ listMessages: vi.fn(), postMessage: vi.fn() }))
vi.mock('@/composables/portal/useRooms', () => ({ useRooms: () => rooms }))
vi.mock('@/composables/portal/usePortalAuth', () => ({
  // The name in the profile is the sign-in name until another one is chosen.
  usePortalAuth: () => ({ profile: ref({ user_id: 2, display_name: 'bob-sign-in' }) }),
}))

import EventRoomChat from '@/components/portal/EventRoomChat.vue'
import i18n from '@/i18n'

const message = over => ({
  id: 1,
  user_id: 2,
  username: 'Blue-Fox-42',
  badge: null,
  user_deleted: false,
  content: 'Hello',
  sent_at: '2026-12-24T20:00:00Z',
  ...over,
})
let chat
async function openChat(...listed) {
  rooms.listMessages.mockResolvedValue(listed)
  chat = mount(EventRoomChat, {
    props: { eventId: 3 },
    global: { plugins: [i18n], mocks: { $t: i18n.global.t } },
  })
  await flushPromises()
}
const names = () => chat.findAll('.pt-erc-pseudo').map(name => name.text())

beforeEach(() => {
  i18n.global.locale.value = 'fr'
})
afterEach(() => {
  chat.unmount()
  vi.useRealTimers()
})

describe('EventRoomChat', () => {
  it('shows a message just sent under the name and badge the server gives it', async () => {
    await openChat()
    rooms.postMessage.mockResolvedValue(message({ badge: 'admin' }))
    await chat.get('.pt-erc-input').setValue(' Hello ')
    await chat.get('.pt-erc-send').trigger('click')
    await flushPromises()

    expect(rooms.postMessage).toHaveBeenCalledWith(3, 'Hello')
    expect(chat.get('.pt-erc-pseudo').text()).toContain('Blue-Fox-42')
    expect(chat.findComponent({ name: 'StaffBadge' }).props('badge')).toBe('admin')
    expect(chat.get('.pt-erc-msg').classes()).toContain('pt-erc-msg--mine')
    expect(chat.get('.pt-erc-input').element.value).toBe('')
  })

  it('shows once a message the refresh brought back before the answer', async () => {
    vi.useFakeTimers()
    await openChat()
    let answer
    rooms.postMessage.mockReturnValue(new Promise(resolve => (answer = resolve)))
    await chat.get('.pt-erc-input').setValue('Hello')
    await chat.get('.pt-erc-send').trigger('click')
    rooms.listMessages.mockResolvedValue([message()])
    await vi.advanceTimersByTimeAsync(4_000)
    answer(message())
    await flushPromises()

    expect(names()).toEqual(['Blue-Fox-42'])
  })

  it('names the author of a message whose account is gone', async () => {
    await openChat(message({ user_id: null, username: null, user_deleted: true }))
    expect(names()).toEqual(['Utilisateur supprimé'])
  })
})

/**
 * The window of a movie night: it holds the keyboard from its loading on, keeps it when
 * the button just pressed goes away, and gives it back to a button that still exists.
 */
import { beforeEach, describe, it, expect, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { ref } from 'vue'

const { rooms } = vi.hoisted(() => ({
  rooms: {
    getOne: vi.fn(),
    respond: vi.fn(),
    removeMember: vi.fn(),
    cancel: vi.fn(),
    fetchAll: vi.fn(),
  },
}))
vi.mock('@/composables/useConfirm', () => ({ useConfirm: () => vi.fn() }))
vi.mock('vue-router', () => ({
  useRoute: () => ({ query: {} }),
  useRouter: () => ({ resolve: vi.fn() }),
}))
vi.mock('@/composables/portal/useRooms', async () => {
  const { ref: makeRef } = await import('vue')
  return { useRooms: () => ({ ...rooms, events: rooms.events, loading: makeRef(false) }) }
})
vi.mock('@/composables/portal/usePortalAuth', () => ({
  usePortalAuth: () => ({ profile: ref({ user_id: 1 }) }),
}))
vi.mock('@/composables/portal/useNotifications', () => ({
  useNotifications: () => ({
    items: ref([{ id: 9, type: 'event_invitation', read: true, payload: { event_id: 3 } }]),
    unread: ref(0),
    loading: ref(false),
    hasMore: ref(false),
    fetchCount: vi.fn(),
    fetchList: vi.fn(),
    clearUnreadBadge: vi.fn(),
    startPolling: vi.fn(),
    stopPolling: vi.fn(),
  }),
}))

import CalendarButton from '@/components/portal/CalendarButton.vue'
import EventDetailModal from '@/components/portal/EventDetailModal.vue'
import NotificationBell from '@/components/portal/NotificationBell.vue'
import i18n from '@/i18n'

const global = { plugins: [i18n] }
const guest = (user_id, status) => ({ id: user_id, user_id, username: `Guest ${user_id}`, status })
const event = (invitations, creator_user_id = 1) => ({
  id: 3,
  kind: 'private',
  title: 'Test Movie',
  status: 'scheduled',
  scheduled_at: new Date(Date.now() + 86_400_000).toISOString(),
  max_participants: 5,
  tmdb_ids: [],
  invitations,
  creator_user_id,
})
const press = (key, options) =>
  document.activeElement.dispatchEvent(
    new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true, ...options }),
  )
const open = () =>
  mount(EventDetailModal, { props: { eventId: 3 }, global, attachTo: document.body })

beforeEach(() => vi.clearAllMocks())

describe('EventDetailModal, the window', () => {
  it('closes on Escape while it is still loading', async () => {
    rooms.getOne.mockReturnValue(new Promise(() => {}))
    const modal = open()
    await flushPromises()
    expect(document.activeElement).toBe(modal.get('[role="dialog"]').element)
    press('Escape')
    expect(modal.emitted('close')).toHaveLength(1)
    modal.unmount()
  })

  it('is named after the event, and loops Tab', async () => {
    rooms.getOne.mockResolvedValue(event([guest(1, 'accepted')]))
    const modal = open()
    await flushPromises()
    const dialog = modal.get('[role="dialog"]')
    expect(document.activeElement).toBe(dialog.element)
    expect(document.getElementById(dialog.attributes('aria-labelledby')).textContent).toBe(
      'Test Movie',
    )
    const buttons = modal.findAll('button')
    buttons[0].element.focus()
    press('Tab', { shiftKey: true })
    expect(document.activeElement).toBe(buttons.at(-1).element)
    modal.unmount()
  })

  it('keeps the keyboard when the guest just removed takes the button away', async () => {
    rooms.getOne.mockResolvedValueOnce(event([guest(1, 'accepted'), guest(2, 'accepted')]))
    rooms.getOne.mockResolvedValueOnce(event([guest(1, 'accepted'), guest(2, 'removed')]))
    rooms.removeMember.mockResolvedValue({ ok: true })
    const modal = open()
    await flushPromises()
    const remove = modal.get('.pt-evd-invitee-x')
    expect(remove.attributes('aria-label')).toContain('Guest 2')
    remove.element.focus()
    await remove.trigger('click')
    await flushPromises()

    expect(rooms.removeMember).toHaveBeenCalledWith(3, 2)
    expect(modal.find('.pt-evd-invitee-x').exists()).toBe(false)
    expect(document.activeElement).toBe(modal.get('[role="dialog"]').element)
    modal.unmount()
  })

  it.each([
    ['the calendar', CalendarButton, '.pt-cal-trigger', '.pt-cal-item'],
    ['the bell', NotificationBell, '.pt-bell', '.pt-bell-item'],
  ])('gives the keyboard back to %s once closed', async (_, component, trigger, line) => {
    rooms.events = ref([event([guest(1, 'accepted')])])
    rooms.getOne.mockResolvedValue(rooms.events.value[0])
    const opener = mount(component, { global, attachTo: document.body })
    await opener.get(trigger).trigger('click')
    await flushPromises()
    opener.get(line).element.focus()
    await opener.get(line).trigger('click')
    await flushPromises()
    expect(document.activeElement.className).toBe('pt-evd')

    press('Escape')
    await flushPromises()

    expect(opener.find('.pt-evd').exists()).toBe(false)
    expect(document.activeElement).toBe(opener.get(trigger).element)
    opener.unmount()
  })
})

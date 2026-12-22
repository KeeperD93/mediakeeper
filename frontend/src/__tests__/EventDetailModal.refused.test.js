/** The window of a movie night when the server turns an answer down (4xx, its code thrown). */
import { beforeEach, describe, it, expect, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { ref } from 'vue'

const { rooms, showToast } = vi.hoisted(() => ({
  rooms: { getOne: vi.fn(), respond: vi.fn(), removeMember: vi.fn(), cancel: vi.fn() },
  showToast: vi.fn(),
}))
vi.mock('@/composables/useConfirm', () => ({ useConfirm: () => () => Promise.resolve(true) }))
vi.mock('@/composables/useToast', () => ({ useToast: () => ({ showToast }) }))
vi.mock('vue-router', () => ({ useRouter: () => ({ resolve: vi.fn() }) }))
vi.mock('@/composables/portal/useRooms', () => ({ useRooms: () => rooms }))
vi.mock('@/composables/portal/usePortalAuth', () => ({
  usePortalAuth: () => ({ profile: ref({ user_id: 2 }) }),
}))
vi.mock('@/composables/portal/useNotifications', () => ({
  useNotifications: () => ({ fetchCount: vi.fn() }),
}))

import EventDetailModal from '@/components/portal/EventDetailModal.vue'
import i18n from '@/i18n'

const event = (over = {}) => ({
  id: 3,
  kind: 'private',
  title: 'Test Movie',
  status: 'scheduled',
  scheduled_at: new Date(Date.now() + 86_400_000).toISOString(),
  max_participants: 5,
  tmdb_ids: [],
  invitations: [
    { id: 1, user_id: 1, username: 'Alice', status: 'accepted' },
    { id: 2, user_id: 2, username: 'Bob', status: 'pending' },
  ],
  creator_user_id: 1,
  ...over,
})
async function open() {
  const modal = mount(EventDetailModal, {
    props: { eventId: 3 },
    global: { plugins: [i18n], mocks: { $t: i18n.global.t } },
  })
  await flushPromises()
  return modal
}

beforeEach(() => {
  vi.resetAllMocks()
  vi.spyOn(console, 'error').mockImplementation(() => {})
  i18n.global.locale.value = 'fr'
})

describe('EventDetailModal, an answer turned down', () => {
  it('says the evening is full, and shows it so', async () => {
    rooms.getOne.mockResolvedValueOnce(event()).mockResolvedValueOnce(event({ is_full: true }))
    rooms.respond.mockRejectedValue(new Error('event_full'))
    const modal = await open()
    await modal.get('.pt-evd-btn--primary').trigger('click')
    await flushPromises()

    expect(rooms.respond).toHaveBeenCalledWith(3, 'accept')
    expect(showToast.mock.calls).toEqual([
      ["La soirée est complète : la dernière place vient d'être prise.", 'warn'],
    ])
    expect(modal.get('.pt-evd-btn--primary').text()).toBe('Complet')
    expect(modal.emitted('close')).toBeUndefined()
    modal.unmount()
  })

  it('says a guest was removed, then closes on an event no longer theirs', async () => {
    rooms.getOne.mockResolvedValueOnce(event()).mockRejectedValueOnce(new Error('forbidden'))
    rooms.respond.mockRejectedValue(new Error('removed_user'))
    const modal = await open()
    await modal.get('.pt-evd-btn--primary').trigger('click')
    await flushPromises()

    expect(showToast.mock.calls).toEqual([
      ["L'organisateur vous a retiré de cet événement.", 'warn'],
    ])
    expect(modal.emitted('close')).toHaveLength(1)
    modal.unmount()
  })

  it.each([
    ['cancel', '.pt-evd-btn--danger'],
    ['removeMember', '.pt-evd-invitee-x'],
  ])('says when the host cannot %s, and stays open', async (action, button) => {
    const mine = event({
      creator_user_id: 2,
      invitations: [
        { id: 1, user_id: 1, username: 'Alice', status: 'accepted' },
        { id: 2, user_id: 2, username: 'Bob', status: 'accepted' },
      ],
    })
    rooms.getOne.mockResolvedValue(mine)
    rooms[action].mockRejectedValue(new Error('http_502'))
    const modal = await open()
    await modal.get(button).trigger('click')
    await flushPromises()

    expect(showToast.mock.calls).toEqual([['Échec de la sauvegarde.', 'warn']])
    expect(modal.emitted('close')).toBeUndefined()
    modal.unmount()
  })
})

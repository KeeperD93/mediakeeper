/** An address that asks for an event opens its window: where a room not accepted leads. */
import { beforeEach, describe, it, expect, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createMemoryHistory, createRouter } from 'vue-router'
import { ref } from 'vue'

const { rooms, apiGet } = vi.hoisted(() => ({
  rooms: { getOne: vi.fn(), respond: vi.fn() },
  apiGet: vi.fn(),
}))
vi.mock('@/composables/portal/useRooms', () => ({ useRooms: () => rooms }))
vi.mock('@/composables/portal/usePortalAuth', () => ({
  usePortalAuth: () => ({ profile: ref({ user_id: 2 }) }),
}))
vi.mock('@/composables/useApi', async importOriginal => ({
  ...(await importOriginal()),
  useApi: () => ({ apiGet, apiPost: vi.fn() }),
}))

import NotificationBell from '@/components/portal/NotificationBell.vue'
import i18n from '@/i18n'

const event = (invitations = []) => ({
  id: 3,
  kind: 'public',
  title: 'Test Movie Night',
  status: 'scheduled',
  scheduled_at: new Date(Date.now() + 86_400_000).toISOString(),
  max_participants: 5,
  tmdb_ids: [],
  invitations,
  creator_user_id: 1,
})

beforeEach(() => {
  vi.resetAllMocks()
  apiGet.mockResolvedValue({ items: [], unread: 0 })
  i18n.global.locale.value = 'fr'
})

describe('the event an address asks for', () => {
  it('opens over a page already there, and can be accepted', async () => {
    rooms.getOne.mockResolvedValueOnce(event())
    rooms.getOne.mockResolvedValue(event([{ id: 1, user_id: 2, status: 'accepted' }]))
    rooms.respond.mockResolvedValue({ ok: true })
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [{ path: '/portal', name: 'portal-home', component: { template: '<i />' } }],
    })
    await router.push('/portal')
    const bell = mount(NotificationBell, {
      global: { plugins: [router, i18n], mocks: { $t: i18n.global.t } },
    })
    expect(bell.find('.pt-evd').exists()).toBe(false)

    await router.replace({ name: 'portal-home', query: { open: 'event', event: 3 } })
    await flushPromises()
    expect(rooms.getOne).toHaveBeenCalledWith(3)
    // Asked once: a reload must not open it again.
    expect(router.currentRoute.value.fullPath).toBe('/portal')

    const accept = bell.get('.pt-evd-btn--primary')
    expect(accept.text()).toBe('Accepter')
    await accept.trigger('click')
    await flushPromises()
    expect(rooms.respond).toHaveBeenCalledWith(3, 'accept')
    expect(bell.find('.pt-evd-btn--primary').exists()).toBe(false)
    bell.unmount()
  })
})

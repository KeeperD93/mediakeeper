/**
 * Movie night sheet: a guest of the team is marked beside their name, so two
 * guests who read alike stay apart.
 */
import { describe, it, expect, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { ref } from 'vue'
import { createI18n } from 'vue-i18n'
import en from '@/locales/en.json'
import fr from '@/locales/fr.json'

const getOne = vi.fn()
vi.mock('@/composables/useConfirm', () => ({ useConfirm: () => vi.fn() }))
vi.mock('vue-router', () => ({ useRouter: () => ({ resolve: vi.fn() }) }))
vi.mock('@/composables/portal/useRooms', () => ({
  useRooms: () => ({ getOne, respond: vi.fn(), cancel: vi.fn(), removeMember: vi.fn() }),
}))
vi.mock('@/composables/portal/usePortalAuth', () => ({
  usePortalAuth: () => ({ profile: ref({ user_id: 12345 }) }),
}))
vi.mock('@/composables/portal/useNotifications', () => ({
  useNotifications: () => ({ fetchCount: vi.fn() }),
}))

import EventDetailModal from '@/components/portal/EventDetailModal.vue'

async function guests(invitations) {
  getOne.mockResolvedValue({
    id: 1,
    kind: 'movie',
    title: 'Test Movie',
    status: 'scheduled',
    scheduled_at: '2026-06-15T20:00:00Z',
    max_participants: 8,
    accepted_count: invitations.length,
    is_full: false,
    tmdb_ids: [],
    invitations,
    creator_user_id: 12345,
  })
  const i18n = createI18n({ legacy: false, locale: 'fr', messages: { fr, en } })
  const wrapper = mount(EventDetailModal, {
    props: { eventId: 1 },
    global: { plugins: [i18n] },
  })
  await flushPromises()
  return wrapper
}

const guest = (id, username, badge = null) => ({
  id,
  user_id: 1000 + id,
  username,
  badge,
  status: 'accepted',
  invite_count: 1,
})

describe('EventDetailModal staff badge', () => {
  it('marks the guest of the team, and no other', async () => {
    const wrapper = await guests([guest(1, 'Olivia', 'admin'), guest(2, 'Bob')])

    const names = wrapper.findAll('.pt-evd-invitee-name')
    expect(names).toHaveLength(2)
    expect(names[0].find('.mk-staff-badge').exists()).toBe(true)
    expect(names[1].find('.mk-staff-badge').exists()).toBe(false)
    wrapper.unmount()
  })
})

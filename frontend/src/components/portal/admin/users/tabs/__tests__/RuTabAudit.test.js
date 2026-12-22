/** The Audit tab says which Emby account a member was linked to, in both languages. */
import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import i18n from '@/i18n'

const { fetchAudit } = vi.hoisted(() => ({ fetchAudit: vi.fn() }))
vi.mock('@/composables/portal/usePortalAdminUsers', () => ({
  usePortalAdminUsers: () => ({ fetchAudit }),
}))

import RuTabAudit from '@/components/portal/admin/users/tabs/RuTabAudit.vue'

const initial = i18n.global.locale.value

afterEach(() => {
  i18n.global.locale.value = initial
})

const LINKED = { emby_user_id: 'emby-a', emby_username: 'alice', replaced: false }

describe('RuTabAudit', () => {
  it.each([
    ['fr', LINKED, 'Compte Emby : alice'],
    ['en', LINKED, 'Emby account: alice'],
    ['fr', { ...LINKED, replaced: true }, 'Compte Emby : alice, à la place du précédent'],
    ['en', { ...LINKED, replaced: true }, 'Emby account: alice, instead of the former one'],
    ['fr', null, 'Compte Emby donné à un autre compte'],
    ['en', null, 'Emby account given to another account'],
  ])('%s: words a change of Emby link (%o)', async (locale, payload, expected) => {
    i18n.global.locale.value = locale
    fetchAudit.mockResolvedValue({
      items: [{ id: 1, action: 'user.emby_link_changed', payload, created_at: null }],
    })
    const w = mount(RuTabAudit, {
      props: { user: { id: 42 } },
      global: { plugins: [i18n] },
    })
    await flushPromises()

    expect(w.get('.ru-audit-detail').text()).toBe(expected)
  })
})

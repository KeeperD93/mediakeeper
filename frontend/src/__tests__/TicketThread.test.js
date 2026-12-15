import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount } from '@vue/test-utils'
import { ref } from 'vue'

const profileRef = ref({ user_id: 17, role: 'viewer' })

vi.mock('@/i18n', () => ({ getLocale: () => 'fr' }))

vi.mock('vue-i18n', () => ({
  useI18n: () => ({
    t: (key, params) => (params ? `${key}:${JSON.stringify(params)}` : key),
  }),
}))

vi.mock('@/composables/portal/usePortalAuth', () => ({
  usePortalAuth: () => ({ profile: profileRef }),
}))

import TicketThread from '@/components/portal/tickets/TicketThread.vue'

const BASE_TICKET = {
  id: 42,
  description: 'Audio désynchronisé',
  status: 'open',
  created_at: new Date(Date.now() - 30 * 60 * 1000).toISOString(),
  requester: {
    user_id: 17,
    display_name: 'Alice',
    avatar_url: 'https://x.test/a.jpg',
    role: 'viewer',
  },
  replies: [],
}

describe('TicketThread', () => {
  beforeEach(() => {
    profileRef.value = { user_id: 17, role: 'viewer' }
  })

  it('renders the description as the first bubble', () => {
    const w = mount(TicketThread, { props: { ticket: BASE_TICKET } })
    const rows = w.findAll('.tth-row')
    expect(rows).toHaveLength(1)
    expect(rows[0].text()).toContain('Audio désynchronisé')
    expect(rows[0].text()).toContain('Alice')
  })

  it('marks the requester bubble as "mine" when their user_id matches the viewer', () => {
    const w = mount(TicketThread, { props: { ticket: BASE_TICKET } })
    expect(w.find('.tth-row--mine').exists()).toBe(true)
  })

  it('shows the pseudo of an admin author with the staff badge beside it', () => {
    const ticket = {
      ...BASE_TICKET,
      replies: [
        {
          id: 1,
          content: 'Pris en charge.',
          created_at: new Date().toISOString(),
          author: { user_id: 1, display_name: 'Bob', role: 'admin', badge: 'admin' },
        },
      ],
    }
    const w = mount(TicketThread, { props: { ticket } })
    const [requester, admin] = w.findAll('.tth-row')
    expect(admin.classes()).toContain('tth-row--admin')
    expect(admin.find('.tth-name').text()).toBe('Bob')
    const badge = admin.find('.tth-name .mk-staff-badge')
    expect(badge.attributes('aria-label')).toBe('common.administrator')
    expect(badge.attributes('title')).toBe('common.administrator')
    // A member author gets neither the badge nor the staff bubble.
    expect(requester.find('.mk-staff-badge').exists()).toBe(false)
    expect(requester.classes()).not.toContain('tth-row--admin')
  })

  it('shows the resolved footer when the ticket is resolved', () => {
    const w = mount(TicketThread, {
      props: { ticket: { ...BASE_TICKET, status: 'resolved' } },
    })
    expect(w.find('.tth-status-footer--resolved').exists()).toBe(true)
  })

  it('hides the reply form when the ticket is closed', () => {
    const w = mount(TicketThread, {
      props: { ticket: { ...BASE_TICKET, status: 'closed' } },
    })
    expect(w.find('.tth-form').exists()).toBe(false)
    expect(w.find('.tth-status-footer--closed').exists()).toBe(true)
  })

  it('emits the typed reply on submit and clears the textarea', async () => {
    const w = mount(TicketThread, { props: { ticket: BASE_TICKET } })
    const ta = w.find('.tth-input')
    await ta.setValue('Bonjour, je confirme le bug.')
    await w.find('.tth-form').trigger('submit')

    const emitted = w.emitted('reply')
    expect(emitted).toBeTruthy()
    expect(emitted[0][0]).toBe('Bonjour, je confirme le bug.')
    expect(ta.element.value).toBe('')
  })

  it('falls back to the silhouette avatar when no avatar_url is provided', () => {
    const ticket = {
      ...BASE_TICKET,
      requester: { ...BASE_TICKET.requester, avatar_url: null },
    }
    const w = mount(TicketThread, { props: { ticket } })
    // MkAvatar replaces the legacy first-letter span; the silhouette
    // icon is rendered inside ``.tth-avatar``.
    expect(w.find('.tth-avatar').exists()).toBe(true)
    expect(w.find('.tth-avatar--fallback').exists()).toBe(false)
  })

  it('renders the deleted-user placeholder for a purged requester', () => {
    const ticket = {
      ...BASE_TICKET,
      requester: null,
      requester_deleted: true,
    }
    const w = mount(TicketThread, { props: { ticket } })
    const row = w.find('.tth-row--anon')
    expect(row.exists()).toBe(true)
    expect(row.text()).toContain('portal.common.deletedUser')
    // Avatar renders the silhouette icon instead of the previous ``?`` letter.
    expect(w.find('.tth-avatar').exists()).toBe(true)
    // No staff badge for an anonymised author.
    expect(row.find('.mk-staff-badge').exists()).toBe(false)
  })

  it('renders the deleted-user placeholder for a purged reply author', () => {
    const ticket = {
      ...BASE_TICKET,
      replies: [
        {
          id: 1,
          content: 'thanks',
          created_at: new Date().toISOString(),
          author: null,
          author_deleted: true,
        },
      ],
    }
    const w = mount(TicketThread, { props: { ticket } })
    const anonRows = w.findAll('.tth-row--anon')
    // One anon row from the reply (the requester is still alive here).
    expect(anonRows.length).toBe(1)
    expect(anonRows[0].text()).toContain('portal.common.deletedUser')
    expect(anonRows[0].text()).toContain('thanks')
  })
})

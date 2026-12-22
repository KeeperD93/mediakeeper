import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { reactive, ref } from 'vue'

const currentTicket = ref(null)
const profileRef = ref({ role: 'viewer' })
const fetchTicket = vi.fn()
const route = reactive({ params: { id: '1' } })

vi.mock('vue-router', () => ({ useRoute: () => route }))

vi.mock('@/i18n', () => ({ getLocale: () => 'fr' }))

vi.mock('vue-i18n', () => ({
  useI18n: () => ({
    t: (key, params) => (params ? `${key}:${JSON.stringify(params)}` : key),
  }),
}))

vi.mock('@/composables/portal/usePortalTickets', () => ({
  usePortalTickets: () => ({
    currentTicket,
    fetchTicket: id => fetchTicket(id),
    replyTicket: vi.fn(),
    updateStatus: vi.fn(),
  }),
}))

vi.mock('@/composables/portal/usePortalAuth', () => ({
  usePortalAuth: () => ({ profile: profileRef }),
}))

vi.mock('@/composables/useToast', () => ({
  useToast: () => ({ showToast: vi.fn() }),
}))

// The thread is covered by its own test — stub it here to keep the
// detail-view checks focused on hero/header/toolbar concerns.
vi.mock('@/components/portal/tickets/TicketThread.vue', () => ({
  default: {
    name: 'TicketThread',
    props: ['ticket'],
    template: '<div class="tth-stub" />',
  },
}))

import PortalTicketDetail from '@/views/portal/PortalTicketDetail.vue'

function setTicket(payload) {
  currentTicket.value = {
    id: 1,
    user_id: 17,
    media_type: 'movie',
    media_title: 'Test Movie',
    issue_type: 'audio',
    priority: 'minor',
    status: 'open',
    description: 'Audio désynchro',
    created_at: '2026-04-28T10:00:00Z',
    updated_at: '2026-04-28T10:00:00Z',
    replies: [],
    emby_item_id: 'emby-mov-1',
    series_emby_id: null,
    selected_seasons: null,
    ...payload,
  }
}

describe('PortalTicketDetail', () => {
  beforeEach(() => {
    profileRef.value = { role: 'viewer' }
    currentTicket.value = null
    route.params = { id: '1' }
    fetchTicket.mockReset()
  })

  it('says when the ticket cannot be opened, and leads back to the others', async () => {
    const answer = Promise.withResolvers()
    fetchTicket.mockReturnValue(answer.promise)
    const push = vi.fn()
    const w = mount(PortalTicketDetail, { global: { mocks: { $router: { push } } } })
    await flushPromises()
    expect(w.text()).toBe('common.loading')

    answer.resolve()
    await flushPromises()
    expect(w.get('[role="alert"]').text()).toBe('portal.tickets.detail.loadFailed')
    await w.get('.ptd-back').trigger('click')
    expect(push).toHaveBeenCalledExactlyOnceWith({ name: 'portal-tickets' })
  })

  it('shows the other ticket the bell leads to, and asks nothing as it is left', async () => {
    fetchTicket.mockImplementation(async id =>
      setTicket({ id: Number(id), media_title: `Film ${id}` }),
    )
    const w = mount(PortalTicketDetail)
    await flushPromises()

    route.params = { id: '2' }
    await flushPromises()
    expect(w.find('.ptd-hero-title').text()).toBe('Film 2')

    route.params = {}
    await flushPromises()
    expect(fetchTicket).not.toHaveBeenCalledWith(undefined)
  })

  it('renders the hero with poster + title for a library ticket', async () => {
    setTicket({})
    const w = mount(PortalTicketDetail)
    await flushPromises()
    expect(w.find('.ptd-hero').exists()).toBe(true)
    expect(w.find('.ptd-hero-poster').attributes('src')).toContain('/api/emby/image/emby-mov-1')
    expect(w.text()).toContain('Test Movie')
  })

  it('uses the compact header for "other" tickets — no hero', async () => {
    setTicket({
      media_type: 'other',
      media_title: 'Bug application',
      emby_item_id: null,
      series_emby_id: null,
    })
    const w = mount(PortalTicketDetail)
    await flushPromises()
    expect(w.find('.ptd-hero').exists()).toBe(false)
    expect(w.find('.ptd-other-header').exists()).toBe(true)
    expect(w.text()).toContain('Bug application')
  })

  it('renders the scope label for a season-targeted series ticket', async () => {
    setTicket({
      media_type: 'season',
      media_title: 'Sample Show',
      emby_item_id: null,
      series_emby_id: 'emby-ser-42',
      selected_seasons: [{ season_number: 2 }],
    })
    const w = mount(PortalTicketDetail)
    await flushPromises()
    expect(w.find('.ptd-hero-scope').text()).toContain('portal.tickets.detail.scope.season')
  })

  it('renders the episodes scope label for episode-targeted tickets', async () => {
    setTicket({
      media_type: 'episode',
      media_title: 'Sample Show',
      emby_item_id: null,
      series_emby_id: 'emby-ser-42',
      selected_seasons: [{ season_number: 1, episodes: [1, 3, 5] }],
    })
    const w = mount(PortalTicketDetail)
    await flushPromises()
    expect(w.find('.ptd-hero-scope').text()).toContain('portal.tickets.detail.scope.episodes')
    expect(w.find('.ptd-hero-scope').text()).toContain('1, 3, 5')
  })

  it('leaves the colons of the timestamps to the translation', async () => {
    setTicket({ updated_at: '2026-04-29T10:00:00Z' })
    const w = mount(PortalTicketDetail)
    await flushPromises()
    const [opened, updated] = w.findAll('.ptd-timestamps span').map(span => span.text())

    expect(opened).toMatch(/^portal\.tickets\.detail\.openedAt \d/)
    expect(updated).toMatch(/^· portal\.tickets\.detail\.updatedAt \d/)
  })

  it('hides the admin status control for non-admin users', async () => {
    setTicket({})
    const w = mount(PortalTicketDetail)
    await flushPromises()
    expect(w.find('.ptd-status-control').exists()).toBe(false)
  })

  it('shows the admin status control when the profile is admin', async () => {
    profileRef.value = { role: 'admin' }
    setTicket({})
    const w = mount(PortalTicketDetail)
    await flushPromises()
    expect(w.find('.ptd-status-control').exists()).toBe(true)
    expect(w.findAll('.ptd-status-select option')).toHaveLength(4)
  })
})

/**
 * Request notifications in the bell (approved, available, rejected) open
 * the title's page.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'

const mocks = vi.hoisted(() => ({
  apiGet: vi.fn(),
  apiPost: vi.fn(),
  push: vi.fn(),
  replace: vi.fn(),
  route: { path: '/portal', query: {}, hash: '' },
}))

vi.mock('vue-i18n', async importOriginal => ({
  ...(await importOriginal()),
  useI18n: () => ({ t: key => key }),
}))
vi.mock('vue-router', () => ({
  useRoute: () => mocks.route,
  useRouter: () => ({ push: mocks.push, replace: mocks.replace }),
}))
vi.mock('@/composables/useApi', () => ({
  useApi: () => ({ apiGet: mocks.apiGet, apiPost: mocks.apiPost }),
}))

import NotificationBell from '@/components/portal/NotificationBell.vue'

function buildBell() {
  return mount(NotificationBell, {
    attachTo: document.body,
    global: {
      stubs: { EventDetailModal: true, PortalLoadMore: true },
      mocks: { $t: key => key },
    },
  })
}

describe('NotificationBell — request notifications', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    mocks.apiPost.mockResolvedValue({})
  })

  it.each(['request_approved', 'request_available', 'request_rejected'])(
    '%s opens the title page',
    async type => {
      mocks.apiGet.mockResolvedValue({
        items: [
          {
            id: 1,
            type,
            read: true,
            created_at: null,
            payload: { tmdb_id: 12345, media_type: 'movie', title: 'Test Movie' },
          },
        ],
        unread: 0,
        has_more: false,
        next_cursor: null,
      })
      const w = buildBell()
      await flushPromises()

      await w.get('.pt-bell').trigger('click')
      await flushPromises()
      document.querySelector('.pt-bell-item').click()
      await flushPromises()

      expect(mocks.push).toHaveBeenCalledWith({
        name: 'portal-media-detail',
        params: { type: 'movie', id: 12345 },
      })
      w.unmount()
    },
  )
})

describe('NotificationBell — opened by a notification of the phone', () => {
  const arriveOn = async query => {
    mocks.apiGet.mockResolvedValue({ items: [] })
    mocks.route.query = query
    const w = buildBell()
    await flushPromises()
    mocks.route.query = {}
    return w
  }

  it('opens itself for what is read there and nowhere else', async () => {
    const w = await arriveOn({ open: 'notifications' })

    const panel = document.querySelector('.pt-bell-popup')
    expect(panel).not.toBeNull()
    // Placed under its button, though it opened as the page was still being built.
    expect(panel.style.top).toMatch(/px$/)
    expect(document.activeElement).toBe(panel)
    w.unmount()
  })

  it('opens the event the address names, and none without a number', async () => {
    const event = w => w.findComponent({ name: 'EventDetailModal' })

    const named = await arriveOn({ open: 'event', event: '3' })
    expect(event(named).props('eventId')).toBe(3)
    expect(document.querySelector('.pt-bell-popup')).toBeNull()
    named.unmount()

    const broken = await arriveOn({ open: 'event', event: 'x' })
    expect(event(broken).exists()).toBe(false)
    broken.unmount()
  })
})

describe('NotificationBell — a message from the administration', () => {
  it('shows what they wrote, not its title alone', async () => {
    const lines = [
      { id: 1, type: 'admin_message', payload: { title: 'Test title', body: 'Two\nlines' } },
      { id: 2, type: 'list_copied', payload: {} },
    ]
    mocks.apiGet.mockResolvedValue({ items: lines.map(n => ({ ...n, read: true })) })
    const w = buildBell()

    await w.get('.pt-bell').trigger('click')
    await flushPromises()

    const texts = [...document.querySelectorAll('.pt-bell-message')].map(el => el.textContent)
    expect(texts.map(text => text.trim())).toEqual(['Two\nlines'])
    w.unmount()
  })
})

describe('NotificationBell — progression notifications', () => {
  beforeEach(() => {
    mocks.push.mockClear()
    mocks.apiPost.mockResolvedValue({})
  })

  it.each(['leaderboard_top3', 'leaderboard_month'])('%s opens the leaderboard', async type => {
    mocks.apiGet.mockResolvedValue({
      items: [{ id: 1, type, read: true, created_at: null, payload: { rank: 2, xp: 10 } }],
      unread: 0,
      has_more: false,
      next_cursor: null,
    })
    const w = buildBell()
    await flushPromises()

    await w.get('.pt-bell').trigger('click')
    await flushPromises()
    document.querySelector('.pt-bell-item').click()
    await flushPromises()

    expect(mocks.push).toHaveBeenCalledWith({ name: 'portal-leaderboard' })
    w.unmount()
  })

  it('a running boost opens the home page, where today digest tells it in full', async () => {
    mocks.apiGet.mockResolvedValue({
      items: [
        {
          id: 1,
          type: 'xp_boost_started',
          read: true,
          created_at: null,
          payload: { name: 'Test Boost', multiplier: 2 },
        },
      ],
      unread: 0,
      has_more: false,
      next_cursor: null,
    })
    const w = buildBell()
    await flushPromises()

    await w.get('.pt-bell').trigger('click')
    await flushPromises()
    document.querySelector('.pt-bell-item').click()
    await flushPromises()

    expect(mocks.push).toHaveBeenCalledWith({ name: 'portal-home' })
    w.unmount()
  })

  it.each(['achievement_unlocked', 'level_up', 'streak_at_risk'])(
    '%s opens the member own profile',
    async type => {
      mocks.apiGet.mockResolvedValue({
        items: [{ id: 1, type, read: true, created_at: null, payload: { level: 2 } }],
        unread: 0,
        has_more: false,
        next_cursor: null,
      })
      const w = buildBell()
      await flushPromises()

      await w.get('.pt-bell').trigger('click')
      await flushPromises()
      document.querySelector('.pt-bell-item').click()
      await flushPromises()

      expect(mocks.push).toHaveBeenCalledWith({ name: 'portal-me' })
      w.unmount()
    },
  )
})

describe('NotificationBell — library arrivals', () => {
  beforeEach(() => {
    mocks.push.mockClear()
    mocks.apiPost.mockResolvedValue({})
  })

  async function clickOne(type, payload) {
    mocks.apiGet.mockResolvedValue({
      items: [{ id: 1, type, read: true, created_at: null, payload }],
      unread: 0,
      has_more: false,
      next_cursor: null,
    })
    const w = buildBell()
    await flushPromises()

    await w.get('.pt-bell').trigger('click')
    await flushPromises()
    document.querySelector('.pt-bell-item').click()
    await flushPromises()
    w.unmount()
  }

  it('a season that landed opens the title page', async () => {
    await clickOne('request_season_available', {
      tmdb_id: 12345,
      media_type: 'tv',
      title: 'Test Show',
      season: 2,
    })

    expect(mocks.push).toHaveBeenCalledWith({
      name: 'portal-media-detail',
      params: { type: 'tv', id: 12345 },
    })
  })

  it('one title of a list opens its own page', async () => {
    await clickOne('list_item_available', {
      tmdb_id: 12345,
      media_type: 'movie',
      title: 'Test Movie',
    })

    expect(mocks.push).toHaveBeenCalledWith({
      name: 'portal-media-detail',
      params: { type: 'movie', id: 12345 },
    })
  })

  it('a batch of titles opens the lists page, which has them all', async () => {
    await clickOne('list_item_available', { count: 3 })

    expect(mocks.push).toHaveBeenCalledWith({ name: 'portal-lists' })
  })

  it('a title whose payload lost its id falls back to the lists page', async () => {
    await clickOne('list_item_available', { title: 'Test Movie' })

    expect(mocks.push).toHaveBeenCalledWith({ name: 'portal-lists' })
  })

  it('a genre arrival opens the page of what the library just got', async () => {
    await clickOne('favorite_genre_added', { count: 2 })

    expect(mocks.push).toHaveBeenCalledWith({
      name: 'portal-category',
      params: { type: 'recently-added' },
    })
  })
})

describe('NotificationBell — an event room that opens', () => {
  it('opens the cinema room itself, not the event detail', async () => {
    mocks.push.mockClear()
    mocks.apiPost.mockResolvedValue({})
    mocks.apiGet.mockResolvedValue({
      items: [
        {
          id: 1,
          type: 'event_room_open',
          read: true,
          created_at: null,
          payload: { event_id: 3, title: 'Test Movie night', scheduled_at: '2026-01-01T21:00:00Z' },
        },
      ],
      unread: 0,
      has_more: false,
      next_cursor: null,
    })
    const w = buildBell()
    await flushPromises()

    await w.get('.pt-bell').trigger('click')
    await flushPromises()
    document.querySelector('.pt-bell-item').click()
    await flushPromises()

    expect(mocks.push).toHaveBeenCalledWith({ name: 'portal-rooms', params: { id: 3 } })
    w.unmount()
  })
})

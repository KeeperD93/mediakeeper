/**
 * Daily digest window: when it opens by itself, the « Compact view » switch the account
 * keeps, every way out closing it for the day, and the news it marks as read.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { nextTick, ref } from 'vue'

import PortalDailyDigestOverlay from '@/components/portal/PortalDailyDigestOverlay.vue'
import DigestCompact from '@/components/portal/daily-digest/DigestCompact.vue'
import DigestFull from '@/components/portal/daily-digest/DigestFull.vue'

const apiGet = vi.fn()
const apiPost = vi.fn()
const apiPut = vi.fn()
const showToast = vi.fn()

vi.mock('vue-router', () => ({ useRouter: () => ({ push: vi.fn() }) }))
vi.mock('vue-i18n', async importOriginal => ({
  ...(await importOriginal()),
  useI18n: () => ({ locale: ref('fr'), t: key => key }),
}))
vi.mock('@/composables/useApi', () => ({ useApi: () => ({ apiGet, apiPost, apiPut }) }))
vi.mock('@/composables/useToast', () => ({ useToast: () => ({ showToast }) }))

const ALICE = 42
const SEEN = '/api/portal/news/seen'
const DISMISS = '/api/portal/daily-digest/dismiss'

const news = (id, extra = {}) => ({
  id,
  title: `Test news ${id}`,
  content: '<p>One short paragraph.</p>',
  image_url: null,
  type: 'announcement',
  pinned: false,
  created_at: '2026-11-12T10:00:00Z',
  is_new: false,
  ...extra,
})

const digest = (extra = {}) => ({
  date: '2026-11-13',
  empty: false,
  me: { display_name: 'Alice', avatar_url: null, avatar_effect: null, tier: 'gold' },
  level: {
    level: 12,
    xp: 340,
    xp_current_level: 300,
    xp_next_level: 500,
    xp_into_level: 40,
    percent: 68,
    maxed: false,
    title_key: 'regular',
    tier: 'gold',
    xp_yesterday: 0,
  },
  recent_adds: [],
  events: [],
  ranking: { position: 0, total: 0, movement: 0, top3: [] },
  quota: { used: 0, max_allowed: 0, unlimited: true, remaining: -1 },
  tickets_open: 0,
  streak: 0,
  next_achievement: null,
  expiry: null,
  news: [],
  for_you: [],
  ...extra,
})

let wrapper

async function open(payload, props = {}) {
  apiGet.mockResolvedValue({ dismissed: false, compact: false, ...payload })
  wrapper = mount(PortalDailyDigestOverlay, { props })
  await flushPromises()
  return wrapper
}

const postedUrls = () => apiPost.mock.calls.map(([url]) => url)

describe('PortalDailyDigestOverlay.vue', () => {
  beforeEach(() => {
    apiGet.mockReset()
    apiPost.mockReset().mockResolvedValue({})
    apiPut.mockReset().mockResolvedValue({ compact: true })
    showToast.mockReset()
    vi.stubGlobal(
      'ResizeObserver',
      class {
        observe() {}
        disconnect() {}
      },
    )
  })

  afterEach(() => {
    wrapper?.unmount()
    vi.unstubAllGlobals()
  })

  it('opens by itself in the view the account keeps', async () => {
    await open({ digest: digest() })
    expect(wrapper.findComponent(DigestFull).exists()).toBe(true)
    wrapper.unmount()

    await open({ compact: true, digest: digest() })
    expect(wrapper.findComponent(DigestCompact).exists()).toBe(true)
    expect(wrapper.find('.dd-switch').attributes('aria-checked')).toBe('true')
  })

  it('stays closed on a day it was closed, or with nothing to show', async () => {
    await open({ dismissed: true, digest: digest() })
    expect(wrapper.find('.dd-panel').exists()).toBe(false)
    wrapper.unmount()

    await open({ digest: digest({ empty: true }) })
    expect(wrapper.find('.dd-panel').exists()).toBe(false)
  })

  it.each([
    ['open', { digest: digest() }, {}],
    ['closed today', { dismissed: true, digest: digest() }, {}],
    ['with nothing to show', { digest: null }, {}],
    ['left to the wizard to open', { digest: digest() }, { auto: false, open: true }],
  ])('says once it has had its turn: %s', async (_, payload, props) => {
    await open(payload, props)
    expect(wrapper.emitted('settled')).toHaveLength(1)
  })

  it('has its turn even when the server does not answer', async () => {
    apiGet.mockRejectedValue(new Error('down'))
    wrapper = mount(PortalDailyDigestOverlay)
    expect(wrapper.emitted('settled')).toBeUndefined()
    await flushPromises()
    expect(wrapper.emitted('settled')).toHaveLength(1)
  })

  it('opens on demand from the avatar menu, even after being closed today', async () => {
    await open({ dismissed: true, digest: digest() }, { auto: false })
    expect(apiGet).not.toHaveBeenCalled()

    await wrapper.setProps({ open: true })
    await flushPromises()

    expect(apiGet).toHaveBeenCalledWith('/api/portal/daily-digest?force=true')
    expect(wrapper.findComponent(DigestFull).exists()).toBe(true)
  })

  it('switches the view at once and saves it for the account', async () => {
    await open({ digest: digest() })

    await wrapper.find('.dd-switch').trigger('click')

    expect(wrapper.findComponent(DigestCompact).exists()).toBe(true)
    expect(wrapper.find('.dd-switch').attributes('aria-checked')).toBe('true')
    expect(apiPut).toHaveBeenCalledWith('/api/portal/daily-digest/view', { compact: true })
  })

  it('puts the view back, with a message, when it cannot be saved', async () => {
    apiPut.mockRejectedValue(new Error('http_500'))
    await open({ digest: digest() })

    await wrapper.find('.dd-switch').trigger('click')
    await flushPromises()

    expect(wrapper.findComponent(DigestFull).exists()).toBe(true)
    expect(showToast).toHaveBeenCalledWith('portal.dailyDigest.viewError', 'err')
  })

  it.each([
    ['the button at the bottom', w => w.find('.dd-cta').trigger('click')],
    ['Escape', () => document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))],
  ])('closes for the day with %s', async (_, close) => {
    await open({ digest: digest() })

    await close(wrapper)
    await flushPromises()

    expect(postedUrls()).toContain(DISMISS)
    expect(wrapper.emitted('close')).toHaveLength(1)
    expect(wrapper.find('.dd-panel').exists()).toBe(false)
  })

  // On a phone the window is the whole screen: without this button nothing closes it.
  it.each([
    [
      'nothing new',
      () => apiGet.mockResolvedValue({ dismissed: false, digest: digest({ empty: true }) }),
      'portal.dailyDigest.empty',
    ],
    [
      'a failed load',
      () => apiGet.mockRejectedValue(new Error('http_500')),
      'portal.dailyDigest.errorLoad',
    ],
    ['a load still running', () => apiGet.mockReturnValue(new Promise(() => {})), 'common.loading'],
  ])('offers the button out with %s, and it closes for the day', async (_, answer, message) => {
    answer()
    wrapper = mount(PortalDailyDigestOverlay, { props: { open: true, auto: false } })
    await flushPromises()
    expect(wrapper.get('.dd-state').text()).toBe(message)

    await wrapper.get('.dd-state-box .dd-cta').trigger('click')
    await flushPromises()

    expect(postedUrls()).toContain(DISMISS)
    expect(wrapper.emitted('close')).toHaveLength(1)
    expect(wrapper.find('.dd-panel').exists()).toBe(false)
  })

  it('closes for the day when a link inside is followed', async () => {
    const event = {
      id: 3,
      title: 'Test party',
      kind: 'public',
      scheduled_at: '2026-11-20T20:00:00Z',
    }
    await open({ digest: digest({ events: [event] }) })

    await wrapper.find('.dd-ev').trigger('click')

    expect(postedUrls()).toContain(DISMISS)
    expect(wrapper.emitted('close')).toHaveLength(1)
  })

  it('marks read on close a news item it showed whole', async () => {
    await open({ digest: digest({ news: [news(7, { is_new: true })] }) })
    expect(postedUrls()).not.toContain('/api/portal/news/read/7?dismissed=true')

    await wrapper.find('.dd-cta').trigger('click')

    expect(postedUrls()).toContain('/api/portal/news/read/7?dismissed=true')
  })

  it('drops the « New » mark as soon as a news item is opened, and reads it once', async () => {
    await open({ digest: digest({ news: [news(7), news(8, { is_new: true })] }) })
    expect(wrapper.find('.dd-new-mini').exists()).toBe(true)

    await wrapper.find('.dd-more-row').trigger('click')
    await nextTick()

    expect(wrapper.find('.dd-new-mini').exists()).toBe(false)
    expect(postedUrls()).toEqual([
      SEEN,
      '/api/portal/news/8/opened',
      '/api/portal/news/read/8?dismissed=true',
    ])

    await wrapper.find('.dd-cta').trigger('click')
    expect(postedUrls().filter(url => url.includes('/news/read/'))).toHaveLength(1)
  })

  it('reads nothing on close that was already read', async () => {
    await open({ digest: digest({ news: [news(7)] }) })

    await wrapper.find('.dd-cta').trigger('click')

    expect(postedUrls()).toEqual([SEEN, DISMISS])
  })

  it('opened by a notification while it reads by itself, sees and reads the newest item', async () => {
    const answers = []
    apiGet.mockImplementation(() => new Promise(resolve => answers.push(resolve)))
    wrapper = mount(PortalDailyDigestOverlay, { props: { open: false, auto: true } })
    await wrapper.setProps({ open: true })
    const items = [news(8, { is_new: true }), news(7)]
    // The one kept for the hour, which the page asks by itself, does not know the item yet.
    for (const [place, list] of [items.slice(1), items].entries()) {
      answers[place]({ dismissed: false, compact: false, digest: digest({ news: list }) })
      await flushPromises()
    }
    expect(wrapper.get('.dd-news-title').text()).toBe('Test news 8')

    await wrapper.find('.dd-cta').trigger('click')
    expect(postedUrls()).toEqual([SEEN, '/api/portal/news/read/8?dismissed=true', DISMISS])
  })

  it('reads once when it is asked for as the page opens', async () => {
    await open({ digest: digest() }, { open: true, auto: true })
    expect(apiGet.mock.calls).toEqual([['/api/portal/daily-digest?force=true']])
    expect(wrapper.emitted('settled')).toHaveLength(1)
  })

  it('leaves a smiley on the item pressed, kept from one view to the other', async () => {
    const none = () => ({ reactions: { counts: {}, mine: null } })
    const items = [news(7, none()), news(8, { ...none(), is_new: true }), news(9)]
    await open({ digest: digest({ news: items }), member: ALICE })
    expect(wrapper.findAll('.nre')).toHaveLength(1)
    await wrapper.find('.dd-more-row').trigger('click')
    apiPut.mockResolvedValueOnce({ reactions: { counts: { love: 1 }, mine: 'love' } })

    await wrapper.get('.dd-more-body [aria-label="portal.news.reactions.more"]').trigger('click')
    await wrapper.get('.dd-more-body [data-smiley="love"]').trigger('click')
    await flushPromises()

    expect(apiPut).toHaveBeenLastCalledWith('/api/portal/news/8/reaction', {
      member: ALICE,
      reaction: 'love',
    })
    const pressed = scope => scope.findAll('[aria-pressed="true"]')
    expect(pressed(wrapper.get('.dd-more-body'))).toHaveLength(1)
    expect(pressed(wrapper.get('.dd-news'))).toHaveLength(0)

    apiPut.mockResolvedValueOnce({ compact: true })
    await wrapper.find('.dd-switch').trigger('click')
    await wrapper.find('.ddc-row-item, .ddc-row-more').trigger('click')
    await wrapper.find('.ddc-row-item').trigger('click')
    expect(pressed(wrapper)).toHaveLength(1)
    // Each title is said once, whatever the view: the last one waited behind « +N ».
    const said = apiPost.mock.calls.filter(([url]) => url === SEEN)
    expect(said).toEqual([[SEEN, { member: ALICE, news: [7, 8, 9] }]])
  })

  it('opens at once, even with nothing new, and only the window rises in', async () => {
    await open({ digest: digest({ empty: true }) }, { open: true, auto: false, chained: true })

    expect(apiGet).toHaveBeenCalledWith('/api/portal/daily-digest?force=true')
    expect(wrapper.find('.dd-panel').classes()).toContain('dd-panel--chained')
    expect(wrapper.find('.dd-state').text()).toBe('portal.dailyDigest.empty')
    expect(document.body.style.overflow).toBe('hidden')

    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
    await flushPromises()
    expect(document.body.style.overflow).toBe('')
  })
})

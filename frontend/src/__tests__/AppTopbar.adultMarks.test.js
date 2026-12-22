/**
 * Admin bell: every title waiting for a decision fits on one line, which leads to
 * the review screen and comes back unread when a newer title arrives.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { nextTick, ref } from 'vue'
import { createI18n } from 'vue-i18n'
import en from '@/locales/en.json'
import fr from '@/locales/fr.json'

const h = vi.hoisted(() => ({
  waiting: null,
  seen: [],
  emby: [],
  push: vi.fn(),
  apiPost: vi.fn(),
}))

vi.mock('@/i18n', () => ({ getLocale: () => 'fr' }))
vi.mock('vue-router', () => ({
  useRoute: () => ({ name: 'home', meta: {} }),
  useRouter: () => ({ push: h.push }),
}))
vi.mock('@/composables/useAuth', () => ({
  useAuth: () => ({ user: ref({ username: 'Alice' }), logout: vi.fn() }),
}))
vi.mock('@/composables/useApi', () => ({
  useApi: () => ({
    apiGet: vi.fn(async url => {
      if (url === '/api/portal/admin/adult-marks/pending') return h.waiting
      if (url === '/api/alerts/seen') return { seen: h.seen }
      if (url === '/api/emby/alerts') return h.emby
      return null
    }),
    apiPost: h.apiPost,
    apiDelete: vi.fn().mockResolvedValue({}),
  }),
}))

import AppTopbar from '@/components/layout/AppTopbar.vue'
import { ADULT_MARKS_REVIEW_EVENT } from '@/constants/adultMarks'

async function mountBar(locale = 'fr') {
  const i18n = createI18n({ legacy: false, locale, messages: { fr, en } })
  const wrapper = mount(AppTopbar, {
    global: {
      plugins: [i18n],
      stubs: { MkAvatar: true, DonationOverlay: true, FeedbackModal: true },
    },
  })
  await flushPromises()
  return wrapper
}
async function openBell(wrapper) {
  await wrapper.find('.tb-action-wrap .tb-action-btn').trigger('click')
  await nextTick()
}

beforeEach(() => {
  h.push.mockClear()
  h.apiPost.mockReset().mockResolvedValue({})
  h.seen = []
  h.emby = []
  h.waiting = { count: 3, latest_id: 12, latest_at: '2026-01-02T10:00:00Z' }
})

describe('AppTopbar titles reported as adult', () => {
  it.each([
    ['fr', 3, 'ADULTE 3 titres signalés à vérifier'],
    ['fr', 1, 'ADULTE 1 titre signalé à vérifier'],
    ['en', 3, 'ADULT 3 reported titles to review'],
    ['en', 1, 'ADULT 1 reported title to review'],
  ])('one line in %s for %i', async (locale, count, shown) => {
    h.waiting = { ...h.waiting, count }
    const wrapper = await mountBar(locale)
    expect(wrapper.find('.tb-badge').text()).toBe('1')
    await openBell(wrapper)
    expect(wrapper.findAll('.tb-notif-item')).toHaveLength(1)
    expect(wrapper.find('.tb-notif-text').text().replace(/\s+/g, ' ')).toBe(shown)
    wrapper.unmount()
  })

  it('leads to the review screen, told to catch up in case it is open already', async () => {
    const catchUp = vi.fn()
    window.addEventListener(ADULT_MARKS_REVIEW_EVENT, catchUp)
    const wrapper = await mountBar()
    await openBell(wrapper)
    await wrapper.find('.tb-notif-act').trigger('click')
    window.removeEventListener(ADULT_MARKS_REVIEW_EVENT, catchUp)
    expect(catchUp).toHaveBeenCalledTimes(1)
    expect(h.push).toHaveBeenCalledExactlyOnceWith({
      path: '/admin/portal',
      query: { tab: 'adultMarks' },
    })
    expect(wrapper.find('.tb-notif-dropdown').exists()).toBe(false)
    wrapper.unmount()
  })

  it('stays read until a newer title arrives', async () => {
    let wrapper = await mountBar()
    await openBell(wrapper)
    expect(h.apiPost).toHaveBeenCalledWith('/api/alerts/seen/adult_marks_12', {})
    wrapper.unmount()

    h.seen = ['adult_marks_12']
    wrapper = await mountBar()
    expect(wrapper.find('.tb-badge').exists()).toBe(false)
    wrapper.unmount()

    h.waiting = { ...h.waiting, latest_id: 13 }
    wrapper = await mountBar()
    expect(wrapper.find('.tb-badge').text()).toBe('1')
    wrapper.unmount()
  })

  it('stays read when the newest title is decided and an older one takes its place', async () => {
    h.seen = ['adult_marks_9', 'adult_marks_12']
    h.waiting = { ...h.waiting, count: 2, latest_id: 11 }
    const wrapper = await mountBar()
    expect(wrapper.find('.tb-badge').exists()).toBe(false)
    await openBell(wrapper)
    expect(wrapper.find('.tb-notif-item').classes()).not.toContain('unread')
    wrapper.unmount()
  })

  it('keeps its place among ten newer alerts', async () => {
    h.emby = Array.from({ length: 10 }, (_, i) => ({
      id: `e${i}`,
      name: `Alert ${i}`,
      date: `2026-02-0${(i % 9) + 1}T10:00:00Z`,
    }))
    const wrapper = await mountBar()
    await openBell(wrapper)
    const lines = wrapper.findAll('.tb-notif-text').map(line => line.text())
    expect(lines).toHaveLength(10)
    expect(lines.at(-1)).toContain('3 titres signalés à vérifier')
    wrapper.unmount()
  })

  it('says nothing when nothing waits', async () => {
    h.waiting = { count: 0, latest_id: null, latest_at: null }
    const wrapper = await mountBar()
    expect(wrapper.find('.tb-badge').exists()).toBe(false)
    await openBell(wrapper)
    expect(wrapper.findAll('.tb-notif-item')).toHaveLength(0)
    wrapper.unmount()
  })
})

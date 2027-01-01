/** Admin bell: what the portal lacks stays on top, one line each, until it is given. */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { nextTick, ref } from 'vue'
import { createI18n } from 'vue-i18n'
import en from '@/locales/en.json'
import fr from '@/locales/fr.json'

const h = vi.hoisted(() => ({ missing: [], seen: [], emby: [], push: vi.fn(), apiPost: vi.fn() }))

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
      if (url === '/api/system/missing-setup') return { missing: h.missing }
      if (url === '/api/alerts/seen') return { seen: h.seen }
      if (url === '/api/emby/alerts') return h.emby
      return null
    }),
    apiPost: h.apiPost,
    apiDelete: vi.fn().mockResolvedValue({}),
  }),
}))

import AppTopbar from '@/components/layout/AppTopbar.vue'

async function openBell(locale = 'fr') {
  const i18n = createI18n({ legacy: false, locale, messages: { fr, en } })
  const wrapper = mount(AppTopbar, {
    global: {
      plugins: [i18n],
      stubs: { MkAvatar: true, DonationOverlay: true, FeedbackModal: true },
    },
  })
  await flushPromises()
  const badge = wrapper.find('.tb-badge')
  const count = badge.exists() ? badge.text() : null
  await wrapper.find('.tb-action-wrap .tb-action-btn').trigger('click')
  await nextTick()
  return { wrapper, count, lines: wrapper.findAll('.tb-notif-item') }
}

beforeEach(() => {
  h.push.mockClear()
  h.apiPost.mockReset().mockResolvedValue({})
  Object.assign(h, { missing: ['tmdb_key', 'country'], seen: [], emby: [] })
})

describe('AppTopbar, a portal to finish setting up', () => {
  it.each([
    ['fr', 'À régler Il manque la clé TMDB', 'À régler Le pays du portail reste à choisir'],
    ['en', 'To do The TMDB key is missing', 'To do The country of the portal is still to choose'],
  ])('has a line in %s for each thing missing', async (locale, key, country) => {
    const { wrapper, count, lines } = await openBell(locale)
    expect(count).toBe('2')
    const texts = lines.map(line => line.get('.tb-notif-text').text().replace(/\s+/g, ' '))
    expect(texts[0]).toContain(key)
    expect(texts[1]).toContain(country)
    expect(wrapper.find('.tb-notif-date').exists()).toBe(false)
    wrapper.unmount()
  })

  it('leads to where each is given', async () => {
    const { wrapper, lines } = await openBell()
    await lines[0].get('.tb-notif-act').trigger('click')
    expect(h.push).toHaveBeenLastCalledWith({ path: '/settings', query: { tab: 'config' } })
    wrapper.unmount()

    const again = await openBell()
    await again.lines[1].get('.tb-notif-act').trigger('click')
    expect(h.push).toHaveBeenLastCalledWith({ path: '/admin/portal', query: { tab: 'settings' } })
    again.wrapper.unmount()
  })

  it('stays on top of ten newer alerts, read or not', async () => {
    h.seen = ['setup_tmdb_key', 'setup_country']
    h.emby = Array.from({ length: 10 }, (_, i) => ({
      id: `e${i}`,
      name: `Alert ${i}`,
      date: `2026-02-0${(i % 9) + 1}T10:00:00Z`,
    }))
    const { wrapper, count, lines } = await openBell()
    expect([lines.length, count]).toEqual([10, '8'])
    expect(lines[0].text()).toContain('Il manque la clé TMDB')
    expect(lines[0].classes()).not.toContain('unread')
    wrapper.unmount()
  })

  it('says nothing once nothing is missing', async () => {
    h.missing = []
    const { wrapper, count, lines } = await openBell()
    expect([count, lines.length]).toEqual([null, 0])
    wrapper.unmount()
  })
})

/** The titles a member keeps an eye on: series in the lists, films in the calendar. */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createI18n } from 'vue-i18n'
import { TOAST_TYPE } from '@/constants/toast'
import en from '@/locales/en.json'
import fr from '@/locales/fr.json'

const h = vi.hoisted(() => ({ apiGet: vi.fn(), apiDelete: vi.fn(), showToast: vi.fn() }))

vi.mock('@/i18n', () => ({ getLocale: () => 'fr' }))
vi.mock('@/composables/useToast', () => ({ useToast: () => ({ showToast: h.showToast }) }))
vi.mock('@/composables/useApi', () => ({
  useApi: () => ({ apiGet: h.apiGet, apiDelete: h.apiDelete }),
  resolveScopedError: (_scope, code) => code,
}))

import FollowedTitles from '@/components/portal/follows/FollowedTitles.vue'

const SHOWS = [
  { tmdb_id: 501, media_type: 'tv', title: 'Test Show', poster_url: 'https://img.test/a.jpg' },
  { tmdb_id: 502, media_type: 'tv', title: 'Other Show', poster_url: null },
]
const film = (tmdb_id, release_date, is_out = false) => ({
  tmdb_id,
  media_type: 'movie',
  title: `Test Movie ${tmdb_id}`,
  poster_url: null,
  release_date,
  is_out,
})

let wrapper

async function mountList(mediaType, items, next_cursor = null) {
  if (items) h.apiGet.mockResolvedValue({ items, next_cursor })
  const i18n = createI18n({ legacy: false, locale: 'fr', messages: { fr, en } })
  wrapper = mount(FollowedTitles, {
    props: { mediaType },
    global: {
      plugins: [i18n],
      mocks: { $t: i18n.global.t },
      stubs: { RouterLink: { props: ['to'], template: '<a><slot /></a>' } },
    },
  })
  await flushPromises()
}

const titles = () => wrapper.findAll('.flw-title').map(title => title.text())

beforeEach(() => {
  vi.clearAllMocks()
  vi.spyOn(console, 'error').mockImplementation(() => {})
  h.apiDelete.mockResolvedValue({ success: true })
})
afterEach(() => {
  wrapper.unmount()
  vi.restoreAllMocks()
})

describe('FollowedTitles', () => {
  it('lists the followed series, each leading to its page', async () => {
    await mountList('tv', SHOWS)

    expect(h.apiGet).toHaveBeenCalledExactlyOnceWith('/api/portal/follows/series')
    expect(titles()).toEqual(['Test Show', 'Other Show'])
    expect(wrapper.findAll('img')).toHaveLength(1)
    expect(wrapper.find('.flw-date').exists()).toBe(false)
    const link = wrapper.findComponent('.flw-link')
    expect(link.props('to')).toEqual({
      name: 'portal-media-detail',
      params: { type: 'tv', id: 501 },
    })
  })

  it('gives each film its day, as the server says it', async () => {
    await mountList('movie', [film(1, '2027-03-10'), film(2, '2026-01-01', true), film(3, null)])

    expect(h.apiGet).toHaveBeenCalledExactlyOnceWith('/api/portal/follows/releases')
    expect(wrapper.findAll('.flw-date').map(date => date.text())).toEqual([
      'Sortie le 10 mars 2027',
      'Sorti le 1 janvier 2026',
      'Date de sortie inconnue',
    ])
  })

  it('takes away the one asked for, once the server did', async () => {
    await mountList('tv', SHOWS)
    const button = wrapper.findAll('.flw-remove')[0]
    expect(button.attributes('aria-label')).toBe('Ne plus suivre Test Show')

    await button.trigger('click')
    await flushPromises()

    expect(h.apiDelete).toHaveBeenCalledExactlyOnceWith('/api/portal/follows/series/501')
    expect(titles()).toEqual(['Other Show'])
  })

  it('keeps a title the server did not let go of', async () => {
    h.apiDelete.mockRejectedValue(new Error('http_500'))
    await mountList('tv', SHOWS)
    await wrapper.find('.flw-remove').trigger('click')
    await flushPromises()

    expect(titles()).toEqual(['Test Show', 'Other Show'])
  })

  it('adds the next page, a film put off since at its new place only', async () => {
    await mountList('movie', [film(1, '2027-03-10'), film(2, '2027-03-11')], 'a+b')
    h.apiGet.mockResolvedValue({
      items: [film(3, '2027-04-01'), film(1, '2027-06-01')],
      next_cursor: null,
    })

    await wrapper.find('.pmlm').trigger('click')
    await flushPromises()

    expect(h.apiGet).toHaveBeenLastCalledWith('/api/portal/follows/releases?cursor=a%2Bb')
    expect(titles()).toEqual(['Test Movie 2', 'Test Movie 3', 'Test Movie 1'])
    expect(wrapper.find('.pmlm').exists()).toBe(false)
  })

  it('keeps the page it has when the next one does not come, and offers it again', async () => {
    await mountList('tv', SHOWS, 'next')
    h.apiGet.mockRejectedValue(new Error('http_502'))

    await wrapper.find('.pmlm').trigger('click')
    await flushPromises()

    expect(titles()).toEqual(['Test Show', 'Other Show'])
    expect(h.showToast).toHaveBeenCalledExactlyOnceWith(
      "Ces titres n'ont pas pu être chargés.",
      TOAST_TYPE.ERR,
    )
    expect(wrapper.find('.pmlm').attributes('disabled')).toBeUndefined()
  })

  it('does not call a list empty while other pages are left', async () => {
    await mountList('tv', SHOWS.slice(0, 1), 'next')

    await wrapper.find('.flw-remove').trigger('click')
    await flushPromises()

    expect(titles()).toEqual([])
    expect(wrapper.text()).not.toContain('Vous ne suivez aucune série')
    expect(wrapper.find('.pmlm').exists()).toBe(true)
  })

  it('tells how to start when there is nothing', async () => {
    await mountList('movie', [])

    expect(wrapper.text()).toContain('Me prévenir à la sortie')
  })

  it('does not pass a failure for an empty list, and tries again', async () => {
    h.apiGet.mockRejectedValueOnce(new Error('http_502'))
    await mountList('tv')
    expect(wrapper.find('[role="alert"]').text()).toContain("n'ont pas pu être chargés")

    h.apiGet.mockResolvedValue({ items: SHOWS })
    await wrapper.find('.flw-retry').trigger('click')
    await flushPromises()

    expect(titles()).toHaveLength(2)
  })

  it('says when a page was asked for', async () => {
    await mountList('tv', SHOWS)
    await wrapper.find('.flw-link').trigger('click')

    expect(wrapper.emitted('open')).toHaveLength(1)
  })
})

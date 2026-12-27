/** The year in review: every figure on the page comes from the server, none is made up. */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { nextTick, reactive } from 'vue'

const h = vi.hoisted(() => ({ route: null, apiGet: vi.fn(), apiPost: vi.fn(), push: vi.fn() }))
vi.mock('vue-router', () => ({ useRoute: () => h.route }))
vi.mock('@/composables/useApi', () => ({
  useApi: () => ({ apiGet: h.apiGet, apiPost: h.apiPost }),
}))
vi.mock('@/components/portal/wrapped/scenes/YearStage.vue', () => ({
  default: {
    name: 'YearStage',
    props: ['review'],
    emits: ['summary', 'end'],
    template: '<div class="stage" />',
  },
}))
vi.mock('@/composables/usePrefersReducedMotion', async () => {
  const { ref } = await import('vue')
  return { usePrefersReducedMotion: () => ref(true) }
})

import i18n, { applyLocaleEphemeral } from '@/i18n'
import PortalWrapped from '@/views/portal/PortalWrapped.vue'

const title = (media_type, name, more = {}) => ({
  title: name,
  media_type,
  tmdb_id: null,
  emby_item_id: null,
  poster_url: null,
  minutes: 90,
  ...more,
})
const YEAR = {
  years: [2026, 2025],
  year: 2025,
  in_progress: false,
  minutes: (12 * 24 + 4) * 60,
  movies: 48,
  episodes: 1,
  months: Array.from({ length: 12 }, (_, i) => ({ month: i + 1, minutes: i === 2 ? 2760 : 90 })),
  genres: [
    { id: 28, percentage: 40, count: 12 },
    { id: 35, percentage: 20, count: 6 },
  ],
  trophies: {
    count: 7,
    hardest: [
      {
        id: 'movie_buff_5',
        name_key: 'portal.achievements.movieBuff',
        icon: 'Film',
        rarity: 'legendary',
      },
    ],
  },
  levels: { gained: 3, reached: 9 },
  top_movies: [
    title('movie', 'Test Movie', { tmdb_id: 601, poster_url: '/api/emby/image/1?type=Primary' }),
  ],
  top_series: [title('tv', 'Test Show')],
}

let wrapper

const SUMMARY = { view: 'summary' }

async function visit(query = SUMMARY) {
  h.route = reactive({ name: 'portal-wrapped', query })
  wrapper = mount(PortalWrapped, {
    global: {
      plugins: [i18n],
      mocks: { $t: i18n.global.t, $router: { push: h.push } },
      stubs: { RouterLink: { props: ['to'], template: '<a><slot /></a>' } },
    },
  })
  await flushPromises()
}

const text = () => wrapper.text().replace(/\s+/g, ' ')
const figures = () =>
  Object.fromEntries(
    wrapper
      .findAll('.yf-tile')
      .map(tile => [tile.find('dt').text().replace(/\s+/g, ' '), tile.find('dd').text()]),
  )
const years = () => wrapper.findAllComponents('.yr-year')

beforeEach(async () => {
  await applyLocaleEphemeral('fr')
  h.apiGet.mockReset().mockResolvedValue(YEAR)
  h.apiPost.mockReset().mockResolvedValue({ success: true })
  h.push.mockReset()
  vi.spyOn(console, 'error').mockImplementation(() => {})
})
afterEach(() => {
  wrapper.unmount()
  vi.restoreAllMocks()
})

describe('PortalWrapped', () => {
  it('opens on the scenes, and goes to the summary and back without asking again', async () => {
    await visit({ year: '2025' })
    const stage = wrapper.getComponent({ name: 'YearStage' })
    expect(stage.props('review')).toEqual(YEAR)
    expect(wrapper.find('.yr').exists()).toBe(false)

    stage.vm.$emit('summary')
    expect(h.push).toHaveBeenCalledWith({ query: { year: 2025, ...SUMMARY } })
    h.route.query = { year: '2025', ...SUMMARY }
    await flushPromises()

    expect(wrapper.find('.stage').exists()).toBe(false)
    expect(wrapper.getComponent('.yr-open').props('to')).toEqual({ query: { year: 2025 } })
    expect(h.apiGet).toHaveBeenCalledTimes(1)
  })

  it('counts as looked at from the last scene, not from the first', async () => {
    await visit({ year: '2025' })
    expect(h.apiPost).not.toHaveBeenCalled()

    wrapper.getComponent({ name: 'YearStage' }).vm.$emit('end')
    expect(h.apiPost).toHaveBeenCalledWith('/api/portal/year-in-review/seen', { year: 2025 })
  })

  it('counts as looked at from its summary, each year on its own', async () => {
    let answer
    h.apiGet.mockReturnValue(new Promise(done => (answer = done)))
    await visit()
    expect(h.apiPost).not.toHaveBeenCalled()
    answer(YEAR)
    await flushPromises()
    expect(h.apiPost.mock.calls.map(([, body]) => body)).toEqual([{ year: 2025 }])

    h.apiGet.mockResolvedValue({ ...YEAR, year: 2026 })
    h.route.query = { year: '2026', ...SUMMARY }
    await flushPromises()
    expect(h.apiPost.mock.calls.map(([, body]) => body)).toEqual([{ year: 2025 }, { year: 2026 }])
  })

  it('has nothing looked at when there is nothing to show', async () => {
    h.apiGet.mockResolvedValue({ years: [], year: null })
    await visit()
    expect(h.apiPost).not.toHaveBeenCalled()
  })

  it('keeps what it shows from My profile to the summary: the address only gains its year', async () => {
    h.apiGet.mockResolvedValueOnce(YEAR).mockRejectedValue(new Error('http_503'))
    await visit({})
    h.route.query = { year: '2025', ...SUMMARY }
    await nextTick()
    expect(figures()).toMatchObject({ 'films vus': '48' })

    h.route.query = {}
    await flushPromises()
    expect(wrapper.find('.stage').exists()).toBe(true)
    expect(h.apiGet).toHaveBeenCalledTimes(1)
  })

  it('plays no scene of a year while another one loads', async () => {
    await visit({ year: '2025', ...SUMMARY })
    let answer
    h.apiGet.mockReturnValue(new Promise(done => (answer = done)))
    // The bell leads to the scenes of the year it announces.
    h.route.query = { year: '2026' }
    await flushPromises()
    expect(wrapper.find('.stage').exists()).toBe(false)

    answer({ ...YEAR, year: 2026 })
    await flushPromises()
    expect(wrapper.getComponent({ name: 'YearStage' }).props('review').year).toBe(2026)
  })

  it('shows the figures of the year, in words that agree with them', async () => {
    await visit()

    expect(wrapper.get('h1').text()).toBe('Rétrospective')
    expect(text()).toContain('Votre année 2025 en chiffres')
    expect(figures()).toEqual({
      'temps de visionnage': '12j 4h',
      'films vus': '48',
      'épisode vu': '1',
      'Mois fort 46 h': 'Mars',
      'trophées gagnés': '7',
      'niveaux gagnés Niveau 9 atteint': '3',
    })
    expect(wrapper.findAll('h2').map(one => one.text())).toEqual([
      'Vos films préférés',
      'Vos séries préférées',
      'Vos genres préférés',
      'Vos plus beaux trophées',
    ])
    expect(wrapper.findAll('.yg-share').map(one => one.text())).toEqual(['40 %', '20 %'])
    expect(wrapper.find('.yr-pill').exists()).toBe(false)
  })

  it('cuts no time to the hour: a month would show more than its year', async () => {
    const months = YEAR.months.map(({ month }) => ({ month, minutes: month === 12 ? 342 : 0 }))
    h.apiGet.mockResolvedValue({ ...YEAR, minutes: 342, months })
    await visit()

    expect(figures()).toMatchObject({
      'temps de visionnage': '5 h 42',
      'Mois fort 5 h 42': 'Décembre',
    })
    expect(wrapper.get('.yv-time').text()).toBe('1 h 30')
  })

  it('reads the same in English', async () => {
    await applyLocaleEphemeral('en')
    await visit()

    expect(wrapper.get('h1').text()).toBe('Year in review')
    expect(figures()).toMatchObject({ 'episode watched': '1', 'Busiest month 46h': 'March' })
  })

  it('leaves out what there was none of, and the levels nothing dates', async () => {
    h.apiGet.mockResolvedValue({
      ...YEAR,
      movies: 0,
      episodes: 0,
      months: YEAR.months.map(({ month }) => ({ month, minutes: 0 })),
      genres: [],
      trophies: { count: 0, hardest: [] },
      levels: null,
      top_movies: [],
      top_series: [],
    })
    await visit()

    expect(figures()).toEqual({ 'temps de visionnage': '12j 4h' })
    expect(wrapper.findAll('h2')).toHaveLength(0)
  })

  it('says a year under way is not over', async () => {
    h.apiGet.mockResolvedValue({ ...YEAR, year: 2026, in_progress: true })
    await visit()

    expect(wrapper.get('.yr-pill').text()).toBe('En cours')
    expect(wrapper.get('.yr-hint').text()).toContain('L’année n’est pas finie')
  })

  it('leads to each year, and reads the one its address names', async () => {
    await visit({ year: '2025', ...SUMMARY })

    expect(
      years().map(link => [link.text(), link.props('to'), link.attributes('aria-current')]),
    ).toEqual([
      ['2026', { query: { year: 2026, ...SUMMARY } }, undefined],
      ['2025', { query: { year: 2025, ...SUMMARY } }, 'page'],
    ])
    h.route.query = { year: '2026', ...SUMMARY }
    await nextTick()
    await flushPromises()

    expect(h.apiGet.mock.calls.map(([url]) => url)).toEqual([
      '/api/portal/year-in-review?year=2025',
      '/api/portal/year-in-review?year=2026',
    ])

    // On the way out: the address loses its year before the page goes.
    Object.assign(h.route, { name: 'portal-me', query: {} })
    await flushPromises()
    expect(h.apiGet).toHaveBeenCalledTimes(2)
  })

  it('gives a favourite its page, and an icon when its poster is gone', async () => {
    await visit()
    const [film, show] = wrapper.findAll('.yv-title')

    expect(wrapper.getComponent('.yv-title').props('to')).toEqual({
      name: 'portal-media-detail',
      params: { type: 'movie', id: 601 },
    })
    expect(show.element.tagName).toBe('DIV')
    expect(show.find('svg').exists()).toBe(true)

    await film.get('img').trigger('error')
    expect(film.find('img').exists()).toBe(false)
    expect(film.find('svg').exists()).toBe(true)
  })

  it('offers another try when the server does not answer', async () => {
    h.apiGet.mockRejectedValueOnce(new Error('http_502'))
    await visit({ year: '2025', ...SUMMARY })
    expect(wrapper.get('[role="alert"]').text()).toContain('n’a pas pu être chargée')

    await wrapper.get('[role="alert"] button').trigger('click')
    await flushPromises()

    expect(h.apiGet).toHaveBeenLastCalledWith('/api/portal/year-in-review?year=2025')
    expect(figures()).toMatchObject({ 'films vus': '48' })
  })

  it('tells a member who never watched anything how a year begins, without any figure', async () => {
    h.apiGet.mockResolvedValue({ years: [], year: null })
    await visit()

    expect(text()).toContain('votre année commencera ici')
    expect(wrapper.getComponent('.yr-action').props('to')).toEqual({ name: 'portal-me' })
    expect(wrapper.find('dl').exists()).toBe(false)
  })

  it('leads back to the other years from one with nothing in it', async () => {
    h.apiGet.mockRejectedValue(new Error('year_not_found'))
    await visit({ year: '2019' })

    expect(text()).toContain('Rien à raconter pour cette année-là')
    expect(wrapper.getComponent('.yr-action').props('to')).toEqual({ query: {} })
  })
})

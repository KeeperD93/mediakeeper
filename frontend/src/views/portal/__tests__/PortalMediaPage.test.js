/**
 * One page per title: a late answer never puts one title on the address of another, and
 * a film and a series of the same number are two titles.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createMemoryHistory, createRouter } from 'vue-router'
import { portalRoutes } from '@/router/routes/portal'

const h = vi.hoisted(() => ({ answers: {} }))

vi.mock('vue-i18n', async importOriginal => ({
  ...(await importOriginal()),
  useI18n: () => ({ t: key => key, locale: { value: 'en' } }),
}))
vi.mock('@/composables/useApi', async importOriginal => ({
  ...(await importOriginal()),
  useApi: () => ({
    // Everything but the title itself (trailer, availability…) answers nothing.
    apiGet: url => h.answers[url.split('/detail/')[1]] ?? Promise.resolve(null),
    apiPost: () => Promise.resolve({ results: {} }),
  }),
}))

const title = (type, id, name) => ({ media_type: type, tmdb_id: id, title: name })
const later = () => {
  let settle
  return { answer: new Promise(resolve => (settle = resolve)), settle: value => settle(value) }
}

let router
let wrapper

async function open(path) {
  router = createRouter({
    history: createMemoryHistory(),
    routes: [
      portalRoutes.find(route => route.name === 'portal-media-detail'),
      { path: '/lists', component: { template: '<p />' } },
    ].map(route => ({ ...route, path: route.path.replace(/^(?!\/)/, '/') })),
  })
  await router.push(path)
  wrapper = mount(
    { template: '<router-view />' },
    {
      global: {
        plugins: [router],
        stubs: {
          DetailHero: { props: ['media'], template: '<h1>{{ media.title }}</h1>' },
          DetailOverview: true,
          DetailCastCrew: true,
          DetailExtras: true,
          DetailCarousels: true,
          DetailCollection: true,
          AddToListOverlay: true,
          TabStrip: true,
        },
      },
    },
  )
  await flushPromises()
}

const go = async path => {
  await router.push(path)
  await flushPromises()
}
const shown = () => wrapper.findAll('h1').map(node => node.text())

beforeEach(() => {
  h.answers = {
    'movie/100': Promise.resolve(title('movie', 100, 'Film A')),
    'tv/100': Promise.resolve(title('tv', 100, 'Series A')),
  }
})

describe('PortalMediaPage', () => {
  it('ignores the answer of a title left before it came', async () => {
    const slow = later()
    h.answers['movie/200'] = slow.answer
    await open('/media/movie/100')
    await go('/media/movie/200')
    expect(shown()).toEqual([])
    await go('/media/movie/100')

    slow.settle(title('movie', 200, 'Film B'))
    await flushPromises()

    expect(shown()).toEqual(['Film A'])
  })

  it('opens the series that bears the number of the film, and the other way round', async () => {
    await open('/media/movie/100')
    await go('/media/tv/100')
    expect(shown()).toEqual(['Series A'])
    await go('/media/movie/100')
    expect(shown()).toEqual(['Film A'])
  })

  it('asks for nothing more on the way out', async () => {
    await open('/media/movie/100')
    h.answers['undefined/undefined'] = Promise.resolve(title('movie', 0, 'Nothing'))
    await go('/lists')
    expect(shown()).toEqual([])
  })
})

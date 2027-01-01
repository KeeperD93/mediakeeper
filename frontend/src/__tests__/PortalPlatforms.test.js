/** Streaming platforms: a card on the home for those the server names, and the page of each. */
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { reactive, ref } from 'vue'
import { shallowMount } from '@vue/test-utils'

const push = vi.fn()
const route = reactive({ params: { slug: '' } })
const home = {}
vi.mock('vue-router', () => ({ useRouter: () => ({ push }), useRoute: () => route }))
vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: key => key }) }))
vi.mock('@/composables/useApi', () => ({ useApi: () => ({ apiPost: vi.fn() }) }))
const ui = ref({})
vi.mock('@/composables/portal/usePortalAuth', () => ({
  usePortalAuth: () => ({ profile: ref({ role: 'viewer' }), ui }),
}))
vi.mock('@/composables/portal/useRequestStatus', () => ({ useRequestStatus: () => ({}) }))
vi.mock('@/composables/portal/usePortalRequestFeedback', () => ({
  usePortalRequestFeedback: () => ({}),
}))
vi.mock('@/composables/portal/usePortalHomeData', () => ({ usePortalHomeData: () => home }))

import CategoryCards from '@/components/portal/CategoryCards.vue'
import PortalDiscoverPage from '@/views/portal/PortalDiscoverPage.vue'
import PortalHome from '@/views/portal/PortalHome.vue'
import PortalProviderPage from '@/views/portal/PortalProviderPage.vue'

function openHome({ platforms, answered = {}, section = 'platforms' }) {
  const none = ref([])
  const rows = ['top20', 'popularMovies', 'popularTv', 'recentEmby', 'upcoming', 'topRatedYear']
  const others = ['recommended', 'oscars', 'family', 'animation', 'heroItems']
  Object.assign(home, Object.fromEntries([...rows, ...others].map(row => [row, none])), {
    becauseYouWatched: ref({ pivot: null, items: [] }),
    platforms: ref(platforms),
    answered: reactive(answered),
    heroExpected: ref(false),
    heroIndex: ref(0),
    heroPaused: ref(false),
    featuredCount: ref(0),
    loadAllData: vi.fn(),
  })
  const wrapper = shallowMount(PortalHome)
  return wrapper
    .findAllComponents(CategoryCards)
    .find(row => row.props('title') === `portal.sections.${section}`)
}

describe('the platforms of the home', () => {
  beforeEach(() => push.mockClear())

  it('shows the ones the server names, in the order of the portal', () => {
    const row = openHome({ platforms: ['hulu', 'prime', 'unknown'], answered: { platforms: true } })
    expect(row.props('items').map(({ label }) => label)).toEqual(['Prime Video', 'Hulu'])
  })

  it('opens the page of the one picked', () => {
    const row = openHome({ platforms: ['netflix'], answered: { platforms: true } })
    row.vm.$emit('select', row.props('items')[0])
    expect(push).toHaveBeenCalledWith({ name: 'portal-provider', params: { slug: 'netflix' } })
  })

  it('holds the place of the row until the server answers, then leaves it when there is none', () => {
    expect(openHome({ platforms: [] }).props('items')).toEqual([])
    expect(openHome({ platforms: [], answered: { platforms: true } })).toBeUndefined()
  })
})

describe('the genres of the home', () => {
  it('leave with the key of the catalog: each would open an empty page', () => {
    const genres = { platforms: [], section: 'genres' }
    expect(openHome(genres).props('items')).toHaveLength(12)
    ui.value = { missing_setup: ['tmdb_key'] }
    expect(openHome(genres)).toBeUndefined()
    ui.value = {}
  })
})

describe('the page of a platform', () => {
  it.each([
    ['tf1plus', 'TF1+', 'tf1plus'],
    ['nowhere', 'Netflix', 'netflix'],
  ])('for %s, is that of %s', (slug, title, key) => {
    route.params.slug = slug
    const page = shallowMount(PortalProviderPage, { global: { mocks: { $route: route } } })
    expect(page.getComponent(PortalDiscoverPage).props()).toMatchObject({
      title,
      endpoint: `/api/portal/catalog/browse-platform/${key}`,
    })
  })
})

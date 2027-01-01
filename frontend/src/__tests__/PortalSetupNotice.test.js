/** The portal without a TMDB key or a country: what an administrator and a member read. */
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { ref } from 'vue'
import { mount, shallowMount } from '@vue/test-utils'

const profile = ref(null)
const ui = ref({})
const refreshAuth = vi.fn()
const list = { items: ref([]), isEmpty: ref(true) }
vi.mock('@/composables/portal/usePortalAuth', () => ({
  usePortalAuth: () => ({ profile, ui, refreshAuth }),
}))
vi.mock('vue-router', () => ({ useRouter: () => ({}), useRoute: () => ({ params: {} }) }))
// Partial: the app's own i18n module, pulled in by a child, needs createI18n.
vi.mock('vue-i18n', async importOriginal => ({
  ...(await importOriginal()),
  useI18n: () => ({ t: key => key }),
}))
vi.mock('@/composables/portal/useRequestStatus', () => ({ useRequestStatus: () => ({}) }))
vi.mock('@/composables/portal/useInfiniteDiscover', () => ({
  useInfiniteDiscover: () => ({
    ...list,
    loading: ref(false),
    hasMore: ref(false),
    sort: ref('popularity'),
    loadMore: vi.fn(),
    observe: vi.fn(),
  }),
}))

import PortalSetupNotice from '@/components/portal/PortalSetupNotice.vue'
import PortalDiscoverPage from '@/views/portal/PortalDiscoverPage.vue'

const link = { props: ['to'], template: '<a :data-to="JSON.stringify(to)"><slot /></a>' }
function open(role, missing) {
  profile.value = { role }
  ui.value = missing ? { missing_setup: missing } : {}
  return mount(PortalSetupNotice, { global: { stubs: { 'router-link': link } } })
}

beforeEach(() => refreshAuth.mockClear())

describe('PortalSetupNotice', () => {
  it('leads an administrator to each thing to give', () => {
    const w = open('admin', ['tmdb_key', 'country'])
    expect(w.findAll('.pt-setup-text').map(line => line.text())).toEqual([
      'portal.setup.tmdbKey',
      'portal.setup.country',
    ])
    expect(w.findAll('a').map(a => JSON.parse(a.attributes('data-to')))).toEqual([
      { path: '/settings', query: { tab: 'config' } },
      { path: '/admin/portal', query: { tab: 'settings' } },
    ])
  })

  it.each(['viewer', 'moderator'])('tells a %s why, with nothing to press', role => {
    const w = open(role, ['tmdb_key'])
    expect(w.text()).toBe('portal.setup.catalogSoon')
    expect(w.find('a').exists()).toBe(false)
  })

  it('reads the account again, in case it was given since', () => {
    open('admin', ['tmdb_key'])
    expect(refreshAuth).toHaveBeenCalledTimes(1)
  })

  it.each([[[]], [undefined]])(
    'shows nothing and asks nothing when nothing is missing',
    missing => {
      const w = open('admin', missing)
      expect(w.find('.pt-setup').exists()).toBe(false)
      expect(refreshAuth).not.toHaveBeenCalled()
    },
  )
})

describe('an empty page of the catalog', () => {
  const text = (missing, props) => {
    ui.value = { missing_setup: missing }
    const page = shallowMount(PortalDiscoverPage, {
      props: { title: 'Test', endpoint: '/test', ...props },
    })
    return page.get('.dmd-empty').text()
  }

  it('says the catalog is not ready without a key, but not of what Emby lists', () => {
    expect(text(['tmdb_key'])).toBe('portal.setup.catalogSoon')
    expect(text(['tmdb_key'], { fromCatalog: false })).toBe('portal.discover.empty')
    expect(text(['country'])).toBe('portal.discover.empty')
  })
})

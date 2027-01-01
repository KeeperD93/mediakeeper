/** My profile, asked by the « Trophy unlocked! » window to open the wall. */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, shallowMount } from '@vue/test-utils'
import { nextTick, reactive, ref } from 'vue'

const mocks = vi.hoisted(() => ({ route: null, apiGet: vi.fn() }))
vi.mock('vue-router', () => ({
  useRoute: () => mocks.route,
  useRouter: () => ({ push: vi.fn(), replace: ({ query }) => (mocks.route.query = query) }),
}))
vi.mock('@/composables/useApi', () => ({
  useApi: () => ({ apiGet: mocks.apiGet, apiPost: vi.fn(), apiPut: vi.fn() }),
}))
vi.mock('@/composables/portal/usePortalAuth', () => ({
  usePortalAuth: () => ({ profile: ref({ display_name: 'Alice' }), replaceProfile: vi.fn() }),
}))

import i18n from '@/i18n'
import PortalMe from '@/views/portal/PortalMe.vue'
import TrophyOverlay from '@/components/portal/profile/TrophyOverlay.vue'

const WALL = '/api/portal/achievements/me'
const tier = (n, status) => ({
  id: `movie_buff_${n}`,
  name_key: 'portal.achievements.movieBuff',
  category: 'watching',
  tier: n,
  status,
})

let wrapper
let trophies

async function visit(query = {}) {
  mocks.route = reactive({ path: '/portal/me', query, hash: '' })
  wrapper = shallowMount(PortalMe, { global: { plugins: [i18n] } })
  await flushPromises()
}
const wall = () => wrapper.findComponent(TrophyOverlay).props()
const reads = () => mocks.apiGet.mock.calls.filter(([url]) => url === WALL).length

describe('PortalMe.vue, opened on a trophy', () => {
  beforeEach(() => {
    trophies = [tier(1, 'unlocked'), tier(2, 'progress')]
    mocks.apiGet
      .mockReset()
      .mockImplementation(async url => (url === WALL ? { items: trophies } : null))
  })
  afterEach(() => wrapper.unmount())

  it('stays closed when nothing asks for it', async () => {
    await visit()
    expect(wall().modelValue).toBe(false)
  })

  it('opens the wall on the trophy won, the tier won and not the next one', async () => {
    await visit({ open: 'trophy', trophy: 'movie_buff_1' })

    expect(wall()).toMatchObject({
      modelValue: true,
      focusTrophyId: 'movie_buff_1',
      selectedCategory: 'watching',
    })
    expect(wall().filteredTrophies.map(trophy => trophy.id)).toEqual(['movie_buff_1'])
    expect(reads()).toBe(1)
    // A reload or a step back does not open it again.
    expect(mocks.route.query).toEqual({})
  })

  it('reads the trophies again when the page was open before the trophy was won', async () => {
    await visit()
    trophies = [tier(1, 'unlocked'), tier(2, 'unlocked'), tier(3, 'progress')]

    mocks.route.query = { open: 'trophy', trophy: 'movie_buff_2' }
    await nextTick()
    await flushPromises()

    expect(reads()).toBe(2)
    expect(wall()).toMatchObject({ modelValue: true, focusTrophyId: 'movie_buff_2' })
    expect(wall().filteredTrophies[0]).toMatchObject({ id: 'movie_buff_2', status: 'unlocked' })
  })

  it.each([[{}], [{ trophy: 'no_such_trophy' }]])('opens the whole wall for %o', async which => {
    await visit({ open: 'trophy', ...which })
    expect(wall()).toMatchObject({ modelValue: true, selectedCategory: 'all', focusTrophyId: null })
  })
})

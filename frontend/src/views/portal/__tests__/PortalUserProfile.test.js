import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

import RankSidebarCard from '@/components/portal/profile/RankSidebarCard.vue'
import i18n from '@/i18n'
import PortalUserProfile from '@/views/portal/PortalUserProfile.vue'

const apiGet = vi.fn()

vi.mock('vue-router', () => ({
  useRoute: () => ({ params: { id: '5' } }),
  useRouter: () => ({ push: vi.fn() }),
}))
vi.mock('@/composables/useApi', () => ({ useApi: () => ({ apiGet }) }))
vi.mock('@/composables/portal/usePortalAchievements', () => ({
  usePortalAchievements: () => ({ fetchUserAchievements: vi.fn().mockResolvedValue([]) }),
}))

const profile = {
  id: 5,
  user_id: 5,
  display_name: 'Alice',
  level: 4,
  xp: 1000,
  is_self: true,
  achievements: { unlocked: 0, total: 10, unlocked_ids: [] },
}

async function mountWith(payload) {
  if (payload instanceof Error) apiGet.mockRejectedValueOnce(payload)
  else apiGet.mockResolvedValue(payload)
  const wrapper = mount(PortalUserProfile, {
    global: {
      plugins: [i18n],
      stubs: { RankSidebarCard: true, MkSpinner: true },
      mocks: { $t: (key, params) => (params ? `${key} ${JSON.stringify(params)}` : key) },
    },
  })
  await flushPromises()
  return wrapper
}

describe('PortalUserProfile.vue, ranking stat', () => {
  beforeEach(() => apiGet.mockReset())

  it('shows the percentile next to a place', async () => {
    const wrapper = await mountWith({ ...profile, ranking: { position: 3, percentile: 12 } })

    expect(wrapper.find('.pt-up-stats small').text()).toBe(
      '· portal.profile.topPercent {"percent":12}',
    )
  })

  it('shows no percentile without a place', async () => {
    const wrapper = await mountWith({ ...profile, ranking: { position: 0, percentile: 0 } })

    expect(wrapper.find('.pt-up-stats small').exists()).toBe(false)
  })
})

describe('PortalUserProfile.vue, level bar', () => {
  beforeEach(() => apiGet.mockReset())

  it('fills the level 1 bar from 0 XP', async () => {
    const wrapper = await mountWith({ ...profile, level: 1, xp: 50 })
    const card = wrapper.findComponent(RankSidebarCard)

    expect(card.props('xpPercent')).toBe(17)
    // The title a level carries comes from the shared curve, as the wizard reads it.
    expect(card.props('titleKey')).toBe('spectator')
  })

  it('names the title of a higher level', async () => {
    const wrapper = await mountWith({ ...profile, level: 12, xp: 7800 })

    expect(wrapper.findComponent(RankSidebarCard).props('titleKey')).toBe('passionate')
  })

  it('rounds a half up, like the own profile and the daily digest', async () => {
    // 14.5 %: a float ratio reads 14.499… and rounded down to 14.
    const wrapper = await mountWith({ ...profile, level: 3, xp: 658 })

    expect(wrapper.findComponent(RankSidebarCard).props('xpPercent')).toBe(15)
  })
})

describe('PortalUserProfile.vue, private profile', () => {
  beforeEach(() => apiGet.mockReset())

  it('shows the illustration zone and the message instead of the profile', async () => {
    const wrapper = await mountWith({ is_private: true })

    expect(wrapper.find('.pt-up-private-art').exists()).toBe(true)
    expect(wrapper.find('h1').text()).toBe('portal.profile.privateProfile.title')
    expect(wrapper.find('.pt-up-private p').text()).toBe('portal.profile.privateProfile.desc')
    expect(wrapper.find('.pt-up-hero').exists()).toBe(false)
  })
})

describe('PortalUserProfile.vue, a page that did not load', () => {
  beforeEach(() => {
    apiGet.mockReset()
    vi.spyOn(console, 'error').mockImplementation(() => {})
  })

  it('says that the member does not exist only when the server said so', async () => {
    const wrapper = await mountWith(new Error('profile_not_found'))
    expect(wrapper.get('.pt-up-empty').text()).toBe('common.notFound')
  })

  it('tells a failure as one, and tries again', async () => {
    const wrapper = await mountWith(new Error('http_502'))
    expect(wrapper.get('[role="alert"]').text()).toBe('common.apiError.loadFailed')
    expect(wrapper.text()).not.toContain('common.notFound')

    apiGet.mockResolvedValueOnce({ ...profile, ranking: { position: 3, percentile: 12 } })
    await wrapper.get('.pt-up-empty button').trigger('click')
    await flushPromises()
    expect(wrapper.get('.pt-up-name').text()).toContain('Alice')
  })
})

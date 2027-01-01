/** The trophy wall, opened again: what was searched there before hides nothing any more. */
import { afterEach, describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import i18n from '@/i18n'
import TrophyOverlay from '@/components/portal/profile/TrophyOverlay.vue'

const WON = {
  id: 'movie_buff_1',
  name_key: 'portal.achievements.movieBuff',
  icon: 'Film',
  category: 'watching',
  status: 'unlocked',
  rarity: 'common',
  stars: 1,
}

let wrapper
afterEach(() => wrapper.unmount())

const rows = () => wrapper.findAll('[data-trophy-id]').map(row => row.attributes('data-trophy-id'))

describe('TrophyOverlay, opened on a trophy after a search', () => {
  it.each([
    ['a search', () => wrapper.get('.ta-search-input').setValue('nothing by that name')],
    ['the filter on rewards', () => wrapper.get('.ta-reward-chip').trigger('click')],
  ])('forgets %s once closed, and shows the trophy', async (_, narrow) => {
    wrapper = mount(TrophyOverlay, {
      props: { modelValue: true, categoriesWithStats: [], filteredTrophies: [WON], iconMap: {} },
      global: { plugins: [i18n] },
    })
    await narrow()
    expect(rows()).toEqual([])

    await wrapper.setProps({ modelValue: false })
    await wrapper.setProps({ modelValue: true, focusTrophyId: WON.id })

    expect(rows()).toEqual([WON.id])
    expect(wrapper.get('.ta-search-input').element.value).toBe('')
    expect(wrapper.find('.ta-reward-chip--active').exists()).toBe(false)
  })
})

/** The categories of the trophy wall are named in the language of whoever reads it. */
import { afterEach, describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import { ref } from 'vue'

vi.mock('@/composables/useApi', () => ({ useApi: () => ({ apiPost: vi.fn() }) }))
vi.mock('@/composables/portal/usePortalAuth', () => ({
  usePortalAuth: () => ({ replaceProfile: vi.fn() }),
}))

import i18n, { applyLocaleEphemeral } from '@/i18n'
import TrophyOverlay from '@/components/portal/profile/TrophyOverlay.vue'
import { useTrophyDisplay } from '@/composables/portal/useTrophyDisplay'

const NAMES = {
  fr: 'Tous Visionnage Assiduité Diversité Spéciaux Communauté Classement Profil Maîtres Secrets',
  en: 'All Watching Dedication Diversity Special Community Ranking Profile Mastery Secrets',
}

let wall
afterEach(() => wall.unmount())

describe('TrophyOverlay.vue, categories', () => {
  it.each(Object.entries(NAMES))('are named in %s', async (locale, names) => {
    await applyLocaleEphemeral(locale)
    let categories
    const page = mount(
      {
        template: '<i />',
        setup: () => {
          categories = useTrophyDisplay(ref([]), ref({})).categoriesWithStats
        },
      },
      { global: { plugins: [i18n] } },
    )
    wall = mount(TrophyOverlay, {
      props: {
        modelValue: true,
        categoriesWithStats: categories.value,
        filteredTrophies: [],
        iconMap: {},
      },
      global: { plugins: [i18n], mocks: { $t: i18n.global.t } },
    })
    page.unmount()

    expect(wall.findAll('.ta-cat-name').map(name => name.text())).toEqual(names.split(' '))
  })
})

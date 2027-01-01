/**
 * Favourite day tile: one bar per day of the week, whatever the language writes
 * for its initials (two « M » in French, two « T » and two « S » in English).
 * And the count of a genre, singular when there is one title.
 */
import { afterEach, describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import { createI18n } from 'vue-i18n'

import StatsGenreCard from '../StatsGenreCard.vue'
import en from '@/locales/en.json'
import fr from '@/locales/fr.json'

vi.mock('vue-i18n', async importOriginal => ({
  ...(await importOriginal()),
  useI18n: () => ({ t: key => key }),
}))

const week = labels => labels.map((label, i) => ({ label, pct: i * 10, top: i === 6 }))
const FRENCH = week(['L', 'M', 'M', 'J', 'V', 'S', 'D'])
const ENGLISH = week(['M', 'T', 'W', 'T', 'F', 'S', 'S'])

function mountCard(weekData) {
  return mount(StatsGenreCard, {
    props: {
      stats: {},
      weekData,
      topDay: 'Sunday',
      genreName: id => id,
      genreColor: {},
      genreEmoji: {},
    },
  })
}

const dayLabels = wrapper => wrapper.findAll('.gc-daybar-wrap .gc-daylabel').map(l => l.text())

describe('StatsGenreCard.vue — favourite day', () => {
  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('draws the seven English days when the language changes, without a key clash', async () => {
    const warn = vi.spyOn(console, 'warn').mockImplementation(() => {})
    const wrapper = mountCard(FRENCH)

    await wrapper.setProps({ weekData: ENGLISH })

    expect(wrapper.findAll('.gc-daybar-wrap')).toHaveLength(7)
    expect(dayLabels(wrapper)).toEqual(['M', 'T', 'W', 'T', 'F', 'S', 'S'])
    expect(warn.mock.calls.flat().join(' ')).not.toContain('Duplicate keys')
  })
})

describe('StatsGenreCard.vue — how many titles of a genre', () => {
  it.each([
    ['fr', ['1 vu', '2 vus']],
    ['en', ['1 view', '2 views']],
  ])('counts them in %s, one alone included', (locale, told) => {
    const i18n = createI18n({ legacy: false, locale, messages: { fr, en } })
    const wrapper = mount(StatsGenreCard, {
      props: {
        stats: { top_genres: [1, 2].map(count => ({ id: count, count, percentage: 50 })) },
        weekData: FRENCH,
        genreName: id => String(id),
        genreColor: {},
        genreEmoji: {},
      },
      global: { mocks: { $t: i18n.global.t } },
    })
    expect(wrapper.findAll('.gc-genre-ccount').map(one => one.text())).toEqual(told)
  })
})

/** Scenes of the year in review mounted one at a time, on what the stage lends them. */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import { nextTick, ref } from 'vue'

const h = vi.hoisted(() => ({ profile: null }))
vi.mock('@/composables/portal/usePortalAuth', () => ({
  usePortalAuth: () => ({ profile: h.profile }),
}))

import i18n, { applyLocaleEphemeral } from '@/i18n'
import YearFigures from '@/components/portal/wrapped/YearFigures.vue'
import SceneCard from '@/components/portal/wrapped/scenes/SceneCard.vue'
import SceneFavorites from '@/components/portal/wrapped/scenes/SceneFavorites.vue'
import SceneMonths from '@/components/portal/wrapped/scenes/SceneMonths.vue'
import SceneOpening from '@/components/portal/wrapped/scenes/SceneOpening.vue'
import SceneRecords from '@/components/portal/wrapped/scenes/SceneRecords.vue'
import SceneRival from '@/components/portal/wrapped/scenes/SceneRival.vue'
import { scenesOf } from '@/components/portal/wrapped/scenes/yearScenes'
import { YEAR_STAGE } from '@/components/portal/wrapped/scenes/yearStageKey'
import { YEAR_SCENE } from '@/constants/yearInReview'
import { BOB, FULL, lent } from './_year'

let wrapper

async function show(scene, review = FULL, stage = {}) {
  wrapper = mount(scene, {
    props: { title: 'Test', review },
    global: {
      plugins: [i18n],
      mocks: { $t: i18n.global.t },
      provide: { [YEAR_STAGE]: lent(stage) },
      stubs: { RouterLink: { props: ['to'], template: '<a><slot /></a>' } },
    },
  })
  await nextTick()
}
const text = selector => wrapper.get(selector).text().replace(/\s+/g, ' ')
const figures = () =>
  Object.fromEntries(
    wrapper
      .findAll('dl > div')
      .map(one => [one.get('dt').text().replace(/\s+/g, ' '), one.get('dd').text()]),
  )
const pictures = () => wrapper.findAll('img').map(image => image.attributes('src'))

beforeEach(async () => {
  await applyLocaleEphemeral('fr')
  h.profile = ref({ display_name: 'Alice', tier: 'gold', avatar_url: null })
})
afterEach(() => wrapper.unmount())

/** The year of `FULL` with other figures for some months. */
const withMonths = (changes, more = {}) => ({
  ...FULL,
  ...more,
  months: FULL.months.map(month => ({ ...month, ...changes[month.month] })),
})

describe('the fullest month', () => {
  it('is the one most time went to, wherever the page names it', async () => {
    const review = withMonths({ 7: { minutes: 2790 } })

    await show(SceneMonths, review)
    expect(text('.sm-month')).toBe('Juillet : 46 h')
    wrapper.unmount()
    await show(SceneCard, review)
    expect(figures()).toMatchObject({ 'Mois fort': 'Juillet' })
    wrapper.unmount()
    await show(YearFigures, review)
    expect(figures()).toMatchObject({ 'Mois fort 46 h': 'Juillet' })
  })

  it('can be the one under way, with nothing but the end of a film begun the month before', async () => {
    const nothing = { minutes: 0, movies: 0, episodes: 0, title: null }
    const after = Object.fromEntries([4, 5, 6, 7, 8, 9, 10, 11, 12].map(n => [n, nothing]))
    const changes = {
      ...after,
      3: { ...nothing, minutes: 90 },
      1: { minutes: 30 },
      2: { minutes: 30 },
    }
    await show(SceneMonths, withMonths(changes, { in_progress: true }))

    expect(wrapper.findAll('.sm-card')).toHaveLength(3)
    expect(text('.sm-month')).toBe('Mars : 1 h 30')
    // It never says there was nothing that month.
    expect(text('.sm-line')).toBe('')
    expect(wrapper.get('.sm').attributes('aria-valuetext')).toBe('Mars : 1 h 30')
  })

  it('says of an empty month that there was nothing', async () => {
    await show(SceneMonths, withMonths({ 10: { minutes: 0, title: null } }))
    await wrapper.get('.sm').trigger('keydown', { key: 'ArrowRight' })

    expect(text('.sm-month')).toBe('Octobre : 0 min')
    expect(text('.sm-line')).toBe('Rien ce mois-là.')
  })
})

describe('the words of a scene', () => {
  it('say twelve titles when there are twelve, not when one comes back', () => {
    const { MONTHS } = YEAR_SCENE
    const said = review =>
      scenesOf(review)
        .find(scene => scene.name === MONTHS)
        .title(i18n.global.t, review)

    expect(said(FULL)).toBe('Douze mois, douze titres')
    const [{ title }] = FULL.months
    expect(said(withMonths({ 2: { title } }))).toBe('Vos mois, vos titres')
  })

  it.each([
    ['fr', 1, '1 soirée ciné organisée avec les autres'],
    ['fr', 2, '2 soirées ciné organisées avec les autres'],
    ['en', 1, '1 evening you held with the others'],
  ])('agree with the number of evenings (%s, %i)', async (locale, count, said) => {
    await applyLocaleEphemeral(locale)
    await show(SceneRecords, {
      ...FULL,
      records: { ...FULL.records, evenings_held: count },
    })

    const record = wrapper.findAll('.sr-record').at(-1)
    const [value, label] = [record.get('dd'), record.get('dt')].map(one => one.text())
    expect(`${value} ${label}`).toBe(said)
  })
})

describe('the pictures of the scenes', () => {
  it('are large where they fill the scene, and those of a card on the wall of the opening', async () => {
    for (const scene of [SceneMonths, SceneFavorites]) {
      await show(scene)
      expect(pictures().length).toBeGreaterThan(0)
      expect(pictures().every(src => src.endsWith('?type=Primary&large=true'))).toBe(true)
      wrapper.unmount()
    }

    await show(SceneOpening)
    expect(pictures().length).toBeGreaterThan(0)
    expect(pictures().every(src => src.endsWith('?type=Primary'))).toBe(true)
  })

  it('are large for two faces, one sent by its member being kept as it is', async () => {
    h.profile.value.avatar_url = '/api/portal/avatars/alice.webp'
    const rival = ref({ ...BOB, avatar_url: '/api/emby/user-image/7' })
    await show(SceneRival, FULL, { rival: { rival } })

    expect(pictures()).toEqual([
      '/api/portal/avatars/alice.webp',
      '/api/emby/user-image/7?large=true',
    ])
  })
})

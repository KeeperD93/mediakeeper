/** A trophy that counts different things, unfolded: which ones count so far, and how many are left. */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import i18n from '@/i18n'
import TrophyRow from '@/components/portal/profile/TrophyRow.vue'

const apiGet = vi.fn()
vi.mock('@/composables/useApi', () => ({ useApi: () => ({ apiGet }) }))

const TROPHY = {
  id: 'globe_trotter_2',
  name_key: 'portal.achievements.globeTrotter',
  status: 'progress',
  rarity: 'common',
  progress: 2,
  threshold: 5,
  has_details: true,
}

let wrapper
async function unfold(answer, ach = {}, locale = 'fr') {
  i18n.global.locale.value = locale
  if (answer instanceof Error) apiGet.mockRejectedValueOnce(answer)
  else apiGet.mockResolvedValueOnce(answer)
  wrapper = mount(TrophyRow, {
    props: { ach: { ...TROPHY, ...ach }, icon: { template: '<i />' }, expanded: true },
    global: { plugins: [i18n], mocks: { $t: i18n.global.t } },
  })
  await flushPromises()
}
const listed = () => wrapper.findAll('.ta-details-list li').map(one => one.text())
const texts = () => wrapper.findAll('.ta-details-text').map(one => one.text())

beforeEach(() => apiGet.mockReset())
afterEach(() => {
  wrapper.unmount()
  i18n.global.locale.value = 'fr'
})

describe('TrophyDetails', () => {
  it('names the languages, by name, and says how many are left', async () => {
    await unfold({ kind: 'languages', counted: ['ja', 'fr', 'cn'], left: 2 })
    expect(apiGet).toHaveBeenCalledExactlyOnceWith(
      '/api/portal/achievements/globe_trotter_2/details',
    )
    expect(wrapper.get('.ta-details-title').text()).toBe('3 langues déjà comptées')
    expect(listed()).toEqual(['Cantonais', 'Français', 'Japonais'])
    expect(texts()).toEqual(['Encore 2 langues pour gagner ce trophée.'])
  })

  it('tells the genre of the series from the one of the movies, and keeps one nobody numbers', async () => {
    await unfold({ kind: 'genres', counted: [10759, 'test genre', 28], left: 0 })
    expect(listed()).toEqual(['Action', 'Action (séries)', 'Test genre'])
    expect(texts()).toEqual([])
  })

  it('puts the decades in the order they came', async () => {
    await unfold({ kind: 'decades', counted: [2010, 1980], left: 1 }, {}, 'en')
    expect(listed()).toEqual(['1980s', '2010s'])
    expect(texts()).toEqual(['1 more decade to earn this trophy.'])
  })

  it('names the libraries as the server does', async () => {
    await unfold({ kind: 'libraries', counted: ['Test Movies'], left: 1 })
    expect(listed()).toEqual(['Test Movies'])
    expect(texts()).toEqual(['Encore 1 bibliothèque pour gagner ce trophée.'])
  })

  it.each([
    ['fr', 'Encore 2 bibliothèques pour gagner ce trophée : Test Cartoons et Test Shows.'],
    ['en', '2 more libraries to earn this trophy: Test Cartoons and Test Shows.'],
  ])('names the libraries left once the server tells them, in %s', async (locale, said) => {
    const left_names = ['Test Shows', 'Test Cartoons']
    await unfold({ kind: 'libraries', counted: [], left: 2, left_names }, {}, locale)
    expect(texts().at(-1)).toBe(said)
  })

  it('says since when the plays count, as long as the trophy is to earn', async () => {
    const answer = {
      kind: 'languages',
      counted: ['fr'],
      left: 2,
      since: '2026-06-30T10:37:07+00:00',
    }
    await unfold(answer)
    expect(texts()).toEqual([
      'Encore 2 langues pour gagner ce trophée.',
      'Seules comptent les lectures enregistrées par MediaKeeper, depuis le 30 juin 2026.',
    ])
    wrapper.unmount()
    await unfold({ ...answer, left: 0 })
    expect(texts()).toEqual([])
  })

  it('says that a trophy earned is kept when its list became too short', async () => {
    await unfold(
      { kind: 'languages', counted: ['fr'], left: 2, since: '2026-06-30T10:37:07+00:00' },
      { status: 'unlocked' },
    )
    expect(texts()).toEqual([
      "Ce trophée reste acquis, même si cette liste ne suffirait plus à le gagner aujourd'hui.",
    ])
  })

  it('says that nothing counts yet', async () => {
    await unfold({ kind: 'languages', counted: [], left: 3 })
    expect(wrapper.find('.ta-details-list').exists()).toBe(false)
    expect(texts()).toEqual([
      'Rien ne compte encore pour ce trophée.',
      'Encore 3 langues pour gagner ce trophée.',
    ])
  })

  it('asks again when it failed, without folding the row', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    await unfold(new Error('http_502'))
    expect(texts()[0]).toContain("Le détail n'a pas pu être chargé.")

    apiGet.mockResolvedValueOnce({ kind: 'languages', counted: ['fr'], left: 0 })
    await wrapper.get('.ta-details-retry').trigger('click')
    await flushPromises()
    expect(listed()).toEqual(['Français'])
    expect(wrapper.emitted('toggle')).toBeUndefined()
  })

  it('asks nothing for a row folded, nor for a trophy that has no details', async () => {
    await unfold({ kind: 'languages', counted: [], left: 3 }, { has_details: false })
    expect(wrapper.find('.ta-row-more').exists()).toBe(false)
    await wrapper.setProps({ ach: TROPHY, expanded: false })
    expect(wrapper.find('.ta-row-more').exists()).toBe(true)
    expect(apiGet).not.toHaveBeenCalled()
  })
})

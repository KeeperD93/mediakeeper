/** The year told in scenes: which there are, what each says, and the buttons of the stage. */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { nextTick, ref } from 'vue'

const h = vi.hoisted(() => ({ apiGet: vi.fn(), reduced: null }))
vi.mock('@/composables/useApi', () => ({ useApi: () => ({ apiGet: h.apiGet }) }))
vi.mock('@/composables/usePrefersReducedMotion', async () => {
  const { ref: made } = await import('vue')
  h.reduced = made(true)
  return {
    usePrefersReducedMotion: () => h.reduced,
    prefersReducedMotion: () => h.reduced.value,
  }
})
vi.mock('@/composables/portal/usePortalAuth', () => ({
  usePortalAuth: () => ({ profile: ref({ display_name: 'Alice', tier: 'gold' }) }),
}))

import i18n, { applyLocaleEphemeral } from '@/i18n'
import YearStage from '@/components/portal/wrapped/scenes/YearStage.vue'
import { YEAR_SCENE_MS } from '@/constants/yearInReview'
import { BOB, FULL, SHORT } from './_year'

let wrapper

async function open(review = FULL) {
  wrapper = mount(YearStage, {
    props: { review },
    attachTo: document.body,
    global: {
      plugins: [i18n],
      mocks: { $t: i18n.global.t },
      stubs: {
        RouterLink: { props: ['to'], template: '<a><slot /></a>' },
        transition: { template: '<slot />' },
      },
    },
  })
  await flushPromises()
}
const text = () => wrapper.get('.yst-scene').text().replace(/\s+/g, ' ')
const titles = () => wrapper.findAll('.yb-scene').map(one => one.attributes('aria-label'))
async function goTo(title) {
  const bar = wrapper.findAll('.yb-scene')
  await bar.find(one => one.attributes('aria-label').endsWith(`: ${title}`)).trigger('click')
  await flushPromises()
}
const play = () => wrapper.get('.yb-tool--play')
const languages = () => wrapper.findAll('.srt-languages li').map(one => one.text())

beforeEach(async () => {
  await applyLocaleEphemeral('fr')
  h.reduced.value = true
  h.apiGet.mockReset().mockResolvedValue(BOB)
  vi.spyOn(console, 'error').mockImplementation(() => {})
  // jsdom draws nothing.
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(null)
})
afterEach(() => {
  wrapper.unmount()
  vi.useRealTimers()
  vi.restoreAllMocks()
})

describe('YearStage, the scenes', () => {
  it('tells a full year in eleven scenes, each named', async () => {
    await open()

    expect(titles()).toEqual(
      [
        '2025',
        'Chaque trait, un jour',
        'Un vrai oiseau de nuit',
        'Douze mois, douze titres',
        'Vos incontournables',
        'Vos records',
        'Votre plus grand rival',
        'Vos genres, à attraper',
        '2 décennies, 2\u00a0langues écoutées',
        '23 trophées',
        'Oiseau de nuit',
      ].map((title, i) => `Scène ${i + 1} sur 11 : ${title}`),
    )
    expect(wrapper.get('h1').text()).toBe('Votre année 2025 en chiffres')
    expect(wrapper.attributes()).toMatchObject({ role: 'dialog', 'aria-modal': 'true' })
  })

  it('says when the last scene is reached, and not before', async () => {
    await open()
    await goTo('23 trophées')
    expect(wrapper.emitted('end')).toBeUndefined()

    await wrapper.get('.yst-next').trigger('click')
    expect(wrapper.emitted('end')).toHaveLength(1)
  })

  it('makes a short and whole year of three movies', async () => {
    await open(SHORT)

    expect(titles().map(one => one.split(' : ')[1])).toEqual([
      '2025',
      'Chaque trait, un jour',
      'Vos incontournables',
      'À votre rythme',
    ])
  })

  it('stops a year under way at its last month', async () => {
    const months = FULL.months.map(month =>
      month.month > 10 ? { ...month, minutes: 0, title: null } : month,
    )
    await open({ ...FULL, in_progress: true, months })
    expect(titles()[3]).toContain('Vos mois, vos titres')
    await goTo('Vos mois, vos titres')

    expect(wrapper.findAll('.sm-card')).toHaveLength(10)
    const fan = wrapper.get('[role="slider"]')
    for (let i = 0; i < 9; i++) await fan.trigger('keydown', { key: 'ArrowRight' })
    expect(fan.attributes('aria-valuenow')).toBe('10')
  })

  it('says every figure in words, whatever the canvas draws', async () => {
    await open()
    expect(text()).toContain('Alice, voici votre année')
    expect(text()).toMatch(/1.460 lectures, 12 mois, une histoire/)

    await goTo('Chaque trait, un jour')
    expect(wrapper.get('[role="slider"]').attributes('aria-valuetext')).toBe('14 août : 7 h 40')
    expect(wrapper.get('.sd-middle .sr-only').text()).toBe('292')

    await goTo('Un vrai oiseau de nuit')
    expect(text()).toContain('Votre moment à vous : le samedi, 22 h.')

    await goTo('Douze mois, douze titres')
    expect(wrapper.get('.sm-month').text()).toBe('Septembre : 46 h')
    expect(wrapper.get('.sm-line').text()).toBe(
      '1 film, 40 épisodes. Votre titre du mois : Test Show 9',
    )

    await goTo('Vos records')
    expect(wrapper.findAll('.sr-record').map(one => one.text().replace(/\s+/g, ' '))).toEqual([
      'votre plus longue séance7 h 40',
      'd’affilée, du 2 septembre au 24 septembre23 jours',
      'séries finies cette année11',
      'de temps regardé de plus qu’en 2024+20 %',
      'Test Movie, le film le plus revu4 fois',
      'Another Movie a ouvert l’année3 janvier',
      'demande exaucée1',
      'ciné organisées avec les autres9 soirées',
    ])

    await goTo('2 décennies, 2\u00a0langues écoutées')
    expect(text()).toContain('Années 2020 : 9 titresLe plus ancien : Test Classic, 1942.')
    expect(languages()).toEqual(['Anglais 80 %', 'Français 20 %'])
    // Not the language they were made in: said to the eye, and to a screen reader.
    const list = wrapper.get('.srt-languages')
    expect(wrapper.get(`[id="${list.attributes('aria-labelledby')}"]`).text()).toBe(
      'Vos titres, par langue écoutée',
    )

    await goTo('Vos genres, à attraper')
    expect(wrapper.findAll('.sg-bubble').map(one => one.text())).toEqual([
      'Science-fiction60 %',
      'Comédie40 %',
    ])

    await goTo('23 trophées')
    expect(text()).toContain('6 niveaux gagnés. Meilleur classement : place 2, en août.')

    await goTo('Oiseau de nuit')
    expect(text()).toContain('Au moins un tiers de votre temps entre 23 h et 6 h.')
  })

  it('leaves the languages out while too few are known, and tells the only one heard', async () => {
    await open({ ...FULL, roots: { ...FULL.roots, languages: [] } })
    await goTo('2 décennies')
    expect(text()).toContain('Le plus ancien : Test Classic, 1942.')
    expect(text()).not.toContain('langue')
    expect(languages()).toEqual([])

    wrapper.unmount()
    await open({ ...FULL, roots: { ...FULL.roots, languages: [{ language: 'fr', titles: 10 }] } })
    await goTo('2 décennies, 1\u00a0langue écoutée')
    expect(languages()).toEqual(['Français 100 %'])
  })

  it('goes round a dial, a week and a fan by the sideways keys, without leaving the scene', async () => {
    await open()
    await goTo('Chaque trait, un jour')
    const dial = wrapper.get('[role="slider"]')
    await dial.trigger('keydown', { key: 'ArrowRight' })
    await dial.trigger('keydown', { key: 'ArrowRight' })
    expect(dial.attributes('aria-valuetext')).toBe('15 août : 45 min')
    for (let i = 0; i < 226; i++) await dial.trigger('keydown', { key: 'ArrowLeft' })
    expect(dial.attributes('aria-valuetext')).toBe('1er janvier : 45 min')

    await goTo('Un vrai oiseau de nuit')
    const week = wrapper.get('[role="slider"]')
    await week.trigger('keydown', { key: 'ArrowLeft' })
    await week.trigger('keydown', { key: 'ArrowLeft' })
    expect(week.attributes('aria-valuetext')).toBe('samedi, de 21 h à 22 h : 10 min')

    await goTo('Douze mois, douze titres')
    await wrapper.get('[role="slider"]').trigger('keydown', { key: 'ArrowLeft' })
    expect(wrapper.get('.sm-month').text()).toBe('Août : 20 h')
    expect(wrapper.findAll('.yb-scene--done')).toHaveLength(3)
  })

  it('turns a favourite over to tell its time, and keeps what it says for a screen reader', async () => {
    await open()
    await goTo('Vos incontournables')
    const [first, second] = wrapper.findAll('.sf-card')

    expect(first.get('.sr-only').text()).toBe('1, Test Movie, 8 h 06, 4 fois')
    expect(first.get('.sf-back').text()).toBe('8 h 064 fois')
    expect(second.get('.sr-only').text()).toBe('2, Third Movie, 1 h 30')
    expect(second.find('img').exists()).toBe(false)
    await first.trigger('click')
    expect(first.attributes('aria-pressed')).toBe('true')

    await wrapper.findAll('.sf-tabs button')[1].trigger('click')
    expect(wrapper.get('.sf-card .sr-only').text()).toBe('1, Test Show, 87 h, 96 épisodes')
  })
})

describe('YearStage, the rival', () => {
  it('asks who it is on a click and not before', async () => {
    await open()
    await goTo('Votre plus grand rival')
    expect(h.apiGet).not.toHaveBeenCalled()
    expect(text()).not.toContain('Bob')

    await wrapper.get('.sv-reveal').trigger('click')
    await flushPromises()

    expect(h.apiGet).toHaveBeenCalledExactlyOnceWith('/api/portal/year-in-review/rival?year=2025')
    expect(text()).toContain('Bob, 9 mois sur 12 à une place l’un de l’autre.')
    expect(wrapper.findAll('.sv-score tr').map(row => row.text())).toEqual([
      '7 Mois devant l’autre5',
      '0 Trophées gagnés dans l’année0',
      '21 Niveau aujourd’hui19',
    ])

    // Found again as they were left.
    await goTo('Vos records')
    await goTo('Votre plus grand rival')
    expect(text()).toContain('Bob, 9 mois')
    expect(h.apiGet).toHaveBeenCalledTimes(1)
  })

  it('shows them once they have flown in, when things move', async () => {
    vi.useFakeTimers()
    h.reduced.value = false
    await open()
    await goTo('Votre plus grand rival')
    await wrapper.get('.sv-reveal').trigger('click')
    await flushPromises()

    expect(wrapper.get('.sv').classes()).toContain('sv--flying')
    expect(wrapper.find('.sv-score').exists()).toBe(false)
    vi.advanceTimersByTime(2300)
    await nextTick()
    expect(wrapper.get('.sv').classes()).toContain('sv--met')
    expect(wrapper.find('.sv-score').exists()).toBe(true)
  })

  it('answers whoever left the scene meanwhile on their way back', async () => {
    let answer
    h.apiGet.mockReturnValue(new Promise(resolve => (answer = resolve)))
    h.reduced.value = false
    await open()
    await goTo('Votre plus grand rival')
    await wrapper.get('.sv-reveal').trigger('click')
    await goTo('Vos records')
    answer(BOB)
    await flushPromises()

    await goTo('Votre plus grand rival')
    expect(wrapper.get('.sv').classes()).toContain('sv--met')
    expect(text()).toContain('Bob, 9 mois')
  })

  it('answers whoever is back on the scene before the server is', async () => {
    let answer
    h.apiGet.mockReturnValue(new Promise(resolve => (answer = resolve)))
    h.reduced.value = false
    await open()
    await goTo('Votre plus grand rival')
    await wrapper.get('.sv-reveal').trigger('click')
    await goTo('Vos records')
    await goTo('Votre plus grand rival')
    expect(wrapper.get('.sv-reveal').attributes('disabled')).toBeDefined()

    answer(BOB)
    await flushPromises()
    expect(wrapper.find('.sv-score').exists()).toBe(true)
    expect(text()).toContain('Bob, 9 mois')
  })

  it('says so when the rival is there no more, and offers another try when the server fails', async () => {
    h.apiGet.mockRejectedValueOnce(new Error('http_502'))
    await open()
    await goTo('Votre plus grand rival')
    await wrapper.get('.sv-reveal').trigger('click')
    await flushPromises()
    expect(text()).toContain('n’a pas pu être appelé')
    expect(wrapper.get('.sv-reveal').text()).toBe('Réessayer')

    h.apiGet.mockRejectedValueOnce(new Error('rival_not_found'))
    await wrapper.get('.sv-reveal').trigger('click')
    await flushPromises()
    expect(text()).toContain('s’est éclipsé')
    expect(wrapper.find('.sv-reveal').exists()).toBe(false)
  })
})

describe('YearStage, its buttons', () => {
  it('plays: the button turns into a pause, icon and name', async () => {
    await open()
    expect(play().attributes()).toMatchObject({
      title: 'Lecture automatique',
      'aria-label': 'Lecture automatique',
    })
    expect(play().find('.lucide-play').exists()).toBe(true)

    await play().trigger('click')
    expect(play().attributes()).toMatchObject({
      title: 'Mettre en pause',
      'aria-label': 'Mettre en pause',
    })
    expect(play().find('.lucide-pause').exists()).toBe(true)
  })

  it('pauses on a second click: the scene stays', async () => {
    vi.useFakeTimers()
    await open()
    await play().trigger('click')
    vi.advanceTimersByTime(YEAR_SCENE_MS)
    await nextTick()
    expect(wrapper.get('[aria-current]').attributes('aria-label')).toContain('Scène 2')

    await play().trigger('click')
    vi.advanceTimersByTime(9 * YEAR_SCENE_MS)
    await nextTick()
    expect(wrapper.get('[aria-current]').attributes('aria-label')).toContain('Scène 2')
    expect(play().attributes('aria-label')).toBe('Lecture automatique')
  })

  it('starts again from the first scene when pressed on the last one', async () => {
    await open()
    await goTo('Oiseau de nuit')
    await play().trigger('click')

    expect(wrapper.get('[aria-current]').attributes('aria-label')).toContain('Scène 1 ')
    expect(play().attributes('aria-label')).toBe('Mettre en pause')
  })

  it('is ready to play again once everything was played', async () => {
    vi.useFakeTimers()
    await open(SHORT)
    await play().trigger('click')
    vi.advanceTimersByTime(3 * YEAR_SCENE_MS)
    await nextTick()
    expect(wrapper.get('[aria-current]').attributes('aria-label')).toContain('Scène 4 sur 4')
    expect(play().attributes('aria-label')).toBe('Mettre en pause')

    vi.advanceTimersByTime(YEAR_SCENE_MS)
    await nextTick()
    expect(play().attributes('aria-label')).toBe('Lecture automatique')
    expect(play().find('.lucide-play').exists()).toBe(true)
  })

  it('stills everything, and brings it back, whatever the device asks', async () => {
    h.reduced.value = false
    await open()
    const still = () => wrapper.classes().includes('yst--calm')
    const button = wrapper.get('[title="Sans animation"]')
    expect([still(), button.attributes('aria-pressed')]).toEqual([false, 'false'])

    await button.trigger('click')
    expect([still(), button.attributes('aria-pressed')]).toEqual([true, 'true'])
    await button.trigger('click')
    expect(still()).toBe(false)
  })

  it('is still from the start for a device that asks for less motion', async () => {
    await open()

    expect(wrapper.classes()).toContain('yst--calm')
  })

  it('leads to the summary from any scene, by its button or by Escape', async () => {
    await open()
    await wrapper.get('[aria-label="Voir le résumé"]').trigger('click')
    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
    await goTo('Oiseau de nuit')
    await wrapper.findAll('.sk-action')[1].trigger('click')

    expect(wrapper.emitted('summary')).toHaveLength(3)
    await wrapper.findAll('.sk-action')[0].trigger('click')
    expect(wrapper.get('[aria-current]').attributes('aria-label')).toContain('Scène 1 ')
  })

  it('reads the same in English', async () => {
    await applyLocaleEphemeral('en')
    await open()

    expect(titles()[0]).toBe('Scene 1 of 11: 2025')
    expect(play().attributes('title')).toBe('Play by itself')
    expect(text()).toContain('Alice, here is your year')

    await goTo('2 decades, 2\u00a0languages heard')
    expect(languages()).toEqual(['English 80%', 'French 20%'])
  })
})

/**
 * Portal admin → debug page → catalogue of the trophies, read with the real texts: how each is
 * earned, who holds it, how far a member is, and what a secret one keeps until asked.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createI18n } from 'vue-i18n'
import en from '@/locales/en.json'
import fr from '@/locales/fr.json'

const listUsers = vi.fn()
const getCatalogue = vi.fn()
const listHolders = vi.fn()
const getMember = vi.fn()
const showToast = vi.fn()
const locale = vi.hoisted(() => ({ value: 'fr' }))
vi.mock('@/composables/portal/usePortalAdminDebug', () => ({
  usePortalAdminDebug: () => ({ listUsers, getCatalogue, listHolders, getMember }),
}))
vi.mock('@/composables/useToast', () => ({ useToast: () => ({ showToast }) }))
vi.mock('@/i18n', () => ({ getLocale: () => locale.value }))

import AdminDebug from '@/components/portal/admin/AdminDebug.vue'

const trophyOf = (id, name, rule, fields = {}) => ({
  id,
  name_key: `portal.achievements.${name}`,
  description_key: `portal.achievements.${name}_desc`,
  icon: 'Film',
  category: 'watching',
  secondary_category: null,
  tier: 1,
  tiers: 5,
  rarity: 'common',
  secret: false,
  threshold: 10,
  xp_reward: 20,
  title_reward: null,
  holders: 0,
  rarity_pct: 0,
  how_to: { rule, values: {} },
  ...fields,
})
const TROPHIES = [
  trophyOf('movie_buff_1', 'movieBuff', 'watch_movies', { holders: 2, rarity_pct: 50 }),
  trophyOf('movie_buff_5', 'movieBuff', 'watch_movies', {
    tier: 5,
    rarity: 'legendary',
    threshold: 1000,
    title_reward: 'portal.titles.projectionist',
  }),
  trophyOf('speed_runner_1', 'speedRunner', 'speed_runner', {
    category: 'special',
    threshold: 1,
    how_to: { rule: 'speed_runner', values: { movies: 5 } },
  }),
  trophyOf('secret_halloween', 'secretHalloween', 'secret_halloween', {
    category: 'secret',
    secondary_category: 'special',
    secret: true,
    tier: 3,
    tiers: 1,
    rarity: 'rare',
    threshold: 1,
    title_reward: 'portal.titles.santaClaus',
    how_to: { rule: 'secret_halloween', values: { day: '10-31' } },
  }),
]
const SINCE = '2026-03-10T12:00:00+00:00'
// On the clock of whoever runs the tests.
const SINCE_SHOWN = new Date(SINCE).toLocaleDateString('fr')
const USERS = [
  { user_id: 1, username: 'alice.login', display_name: 'Alice', role: 'admin', level: 2, xp: 1300 },
  { user_id: 2, username: 'Bob', display_name: 'Bob', role: 'viewer', level: 1, xp: 0 },
]
const memberWith = (held, progress) => ({
  xp: 1300,
  level: 2,
  earns: true,
  items: TROPHIES.map(({ id, threshold }) => ({
    id,
    unlocked: held.includes(id),
    unlocked_at: held.includes(id) ? SINCE : null,
    progress: held.includes(id) ? threshold : progress,
    threshold,
  })),
})

async function openCatalogue(language = 'fr') {
  locale.value = language
  const i18n = createI18n({ legacy: false, locale: language, messages: { fr, en } })
  const wrapper = mount(AdminDebug, {
    attachTo: document.body,
    global: { plugins: [i18n], mocks: { $t: i18n.global.t } },
  })
  await flushPromises()
  await wrapper.findAll('[role="tab"]')[1].trigger('click')
  return wrapper
}

// One space between two parts, whatever the template leaves.
const plain = part => part.text().replace(/\s+/g, ' ')
const names = wrapper => wrapper.findAll('.tfc-name').map(plain)
const search = (wrapper, text) => wrapper.find('input[type="search"]').setValue(text)
const menu = (wrapper, label) => wrapper.find(`select[aria-label="${label}"]`)
const pickMember = (wrapper, id) => wrapper.find('.pt-debug-field select').setValue(id)
const rowOf = (wrapper, tier) =>
  wrapper.findAll('.ttr').find(row => row.text().includes(`Palier ${tier}`))

describe('AdminDebugCatalogue', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    document.body.innerHTML = ''
    listUsers.mockResolvedValue(USERS)
    listHolders.mockResolvedValue([])
    getCatalogue.mockResolvedValue({
      players: 4,
      finished_means: { reached: 85, watched: 75, days: 30 },
      items: TROPHIES,
    })
  })

  it('gathers the tiers of a trophy, with what they give and how many hold them', async () => {
    const wrapper = await openCatalogue()
    expect(names(wrapper)).toEqual(['Cinéphile', 'Speed Runner', 'Trick or Treat Secret'])
    const film = wrapper.find('.tfc').text()
    for (const told of [
      'Voir des films différents en entier',
      'Palier 1',
      '+20 XP',
      '2 joueurs · 50 %',
      'Palier 5',
      'Aucun joueur',
    ]) {
      expect(film).toContain(told)
    }
    expect(wrapper.text()).toContain('arrivé à 85 % du titre')
    expect(wrapper.text()).toContain('4 trophées')
  })

  it('tells how a tier is earned and who holds it, once it is opened', async () => {
    listHolders.mockResolvedValue([
      {
        user_id: 2,
        username: 'Bob',
        display_name: 'Bob',
        unlocked_at: SINCE,
        counted: true,
      },
      { user_id: 9, username: 'carol', display_name: 'Carol', unlocked_at: null, counted: false },
    ])
    const wrapper = await openCatalogue()
    expect(listHolders).not.toHaveBeenCalled()

    await rowOf(wrapper, 5).find('button').trigger('click')
    await flushPromises()

    expect(listHolders).toHaveBeenCalledExactlyOnceWith('movie_buff_5')
    const row = rowOf(wrapper, 5)
    expect(row.find('.ttr-head').attributes('aria-expanded')).toBe('true')
    expect(row.text()).toMatch(/Voir 1\s000 films différents en entier/)
    expect(row.text()).toContain('Titre « Le Projectionniste »')
    const parts = ['.tho-name', '.tho-login', '.tho-date']
    expect(
      row.findAll('.tho-row').map(holder => parts.map(part => holder.find(part).text())),
    ).toEqual([
      ['Bob', '@Bob', SINCE_SHOWN],
      ['Carol', '@carol', 'date inconnue'],
    ])
    expect(row.findAll('.tho-out').map(plain)).toEqual([
      'hors pourcentage : ce compte ne gagne pas de trophées',
    ])
  })

  it('writes the numbers and the days of the rules in the language of the page', async () => {
    for (const [language, once, day] of [
      ['fr', 'Voir 5 films différents en entier dans la même journée.', 'le 31 octobre.'],
      ['en', 'Finish 5 different movies on the same day.', 'on October 31.'],
    ]) {
      const wrapper = await openCatalogue(language)
      const [, special, secret] = wrapper.findAll('.tfc')
      await special.find('.ttr-head').trigger('click')
      expect(special.find('.ttr-text').text()).toBe(once)
      await secret.find('.ttr-head').trigger('click')
      await secret.find('.ttr-panel button').trigger('click')
      expect(secret.find('.ttr-text').text()).toContain(day)
      wrapper.unmount()
    }
  })

  it('finds a secret trophy by its name, accents and case aside, never by what it asks', async () => {
    const wrapper = await openCatalogue()
    await search(wrapper, 'TRICK')
    expect(names(wrapper)).toEqual(['Trick or Treat Secret'])
    await search(wrapper, 'cinephile')
    expect(names(wrapper)).toEqual(['Cinéphile'])
    await search(wrapper, 'horreur')
    expect(names(wrapper)).toEqual([])
    expect(wrapper.text()).toContain('Aucun trophée ne correspond.')
  })

  it('keeps how a secret trophy is earned until asked, its name and its holders apart', async () => {
    listHolders.mockResolvedValue([
      { user_id: 2, username: 'Bob', display_name: 'Bob', unlocked_at: null, counted: true },
    ])
    getMember.mockResolvedValue({ ...memberWith([], 0) })
    const wrapper = await openCatalogue()
    await pickMember(wrapper, 2)
    await flushPromises()
    const secret = wrapper.findAll('.tfc')[2]
    await secret.find('.ttr-head').trigger('click')
    await flushPromises()

    expect(secret.text()).toContain('Bob')
    expect(secret.text()).toContain('Pas encore obtenu')
    for (const kept of ["film d'horreur", 'octobre', '0 / 1', 'Père Noël']) {
      expect(secret.text()).not.toContain(kept)
    }

    await secret.find('.ttr-panel button').trigger('click')
    await flushPromises()
    for (const told of ["Voir un film d'horreur en entier le 31 octobre", '0 / 1', 'Père Noël']) {
      expect(secret.text()).toContain(told)
    }
    // The button is gone: whoever used the keyboard goes on from the text.
    expect(document.activeElement).toBe(secret.find('.ttr-text').element)
  })

  it('narrows the list by category, a secret trophy also under its second one, and by rarity', async () => {
    const wrapper = await openCatalogue()
    await menu(wrapper, 'Catégorie').setValue('special')
    expect(names(wrapper)).toEqual(['Speed Runner', 'Trick or Treat Secret'])
    const rarity = menu(wrapper, 'Rareté')
    expect(rarity.findAll('option').map(one => one.text())).toEqual([
      'Toutes les raretés',
      'Commun',
      'Rare',
      'Légendaire',
    ])
    await rarity.setValue(3)
    expect(names(wrapper)).toEqual(['Trick or Treat Secret'])
    expect(wrapper.text()).toContain('1 trophée')
    // It stands alone: a tier would say that there are others.
    expect(wrapper.find('.ttr-tier').text()).toBe('Rare')
  })

  it('shows how far the member chosen is, and only what they hold when asked', async () => {
    getMember.mockResolvedValue(memberWith(['movie_buff_1'], 1))
    const wrapper = await openCatalogue()
    expect(menu(wrapper, 'Obtenus par ce membre').exists()).toBe(false)
    expect(wrapper.find('.tst').exists()).toBe(false)

    await pickMember(wrapper, 1)
    await flushPromises()
    expect(getMember).toHaveBeenCalledExactlyOnceWith(1)
    expect(rowOf(wrapper, 1).text()).toContain(`Obtenu le ${SINCE_SHOWN}`)
    expect(rowOf(wrapper, 5).text()).toMatch(/1 \/ 1\s000/)

    await menu(wrapper, 'Obtenus par ce membre').setValue('held')
    expect(wrapper.findAll('.ttr')).toHaveLength(1)
    await menu(wrapper, 'Obtenus par ce membre').setValue('missing')
    expect(wrapper.findAll('.ttr')).toHaveLength(3)
  })

  it('never shows the progress of a member chosen before under the name of another', async () => {
    const answers = {}
    getMember.mockImplementation(id => new Promise(resolve => (answers[id] = resolve)))
    const wrapper = await openCatalogue()
    await pickMember(wrapper, 1)
    await pickMember(wrapper, 2)
    answers[2](memberWith([], 7))
    await flushPromises()
    answers[1](memberWith(['movie_buff_1'], 0))
    await flushPromises()
    expect(rowOf(wrapper, 1).text()).toContain('7 / 10')
  })

  it('says a list could not be loaded, and asks for it again', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    getCatalogue.mockRejectedValueOnce(new Error('http_500'))
    listHolders.mockRejectedValueOnce(new Error('http_500'))
    const wrapper = await openCatalogue()
    expect(wrapper.text()).toContain('Échec du chargement.')
    await wrapper.find('[role="alert"] button').trigger('click')
    await flushPromises()

    await rowOf(wrapper, 1).find('button').trigger('click')
    await flushPromises()
    expect(rowOf(wrapper, 1).text()).toContain("La liste n'a pas pu être chargée.")
    await rowOf(wrapper, 1).find('.ttr-panel button').trigger('click')
    await flushPromises()
    expect(rowOf(wrapper, 1).text()).toContain("Personne ne l'a encore.")
  })
})

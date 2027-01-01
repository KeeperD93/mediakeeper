/**
 * Portal admin → debug page → one member, read with the real texts: what the administrator sees
 * of them, and what each action says of its effect before it is sent.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createI18n } from 'vue-i18n'
import en from '@/locales/en.json'
import fr from '@/locales/fr.json'
import { TOAST_TYPE } from '@/constants/toast'

const api = {
  listUsers: vi.fn(),
  getCatalogue: vi.fn(),
  getMember: vi.fn(),
  grantXp: vi.fn(),
  setLevel: vi.fn(),
  unlockAchievement: vi.fn(),
  lockAchievement: vi.fn(),
}
const confirm = vi.fn()
const showToast = vi.fn()
vi.mock('@/composables/portal/usePortalAdminDebug', () => ({ usePortalAdminDebug: () => api }))
vi.mock('@/composables/useConfirm', () => ({ useConfirm: () => confirm }))
vi.mock('@/composables/useToast', () => ({ useToast: () => ({ showToast }) }))
vi.mock('@/i18n', () => ({ getLocale: () => 'fr' }))

import AdminDebug from '@/components/portal/admin/AdminDebug.vue'

const trophyOf = (id, name, fields = {}) => ({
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
  title_reward: null,
  forgets_series: false,
  ...fields,
})
const TROPHIES = [
  trophyOf('movie_buff_1', 'movieBuff'),
  trophyOf('movie_buff_5', 'movieBuff', {
    tier: 5,
    title_reward: 'portal.titles.projectionist',
  }),
  trophyOf('completionist_1', 'completionist', { forgets_series: true }),
  trophyOf('secret_christmas', 'secretChristmas', {
    tier: 3,
    tiers: 1,
    category: 'secret',
    secondary_category: 'special',
    secret: true,
    title_reward: 'portal.titles.santaClaus',
  }),
]
const USERS = [
  { user_id: 1, username: 'alice.login', display_name: 'Alice', role: 'viewer', level: 2, xp: 400 },
  { user_id: 2, username: 'bob', display_name: 'Bob', role: 'viewer', level: 1, xp: 0 },
]
const memberWith = (fields = {}) => ({
  xp: 400,
  level: 2,
  earns: true,
  items: TROPHIES.map(({ id, threshold }) => ({
    id,
    unlocked: id === 'movie_buff_1',
    unlocked_at: null,
    progress: id === 'movie_buff_1' ? threshold : 4,
    threshold,
  })),
  ...fields,
})

function mountOptions() {
  const i18n = createI18n({ legacy: false, locale: 'fr', messages: { fr, en } })
  return {
    attachTo: document.body,
    global: { plugins: [i18n], mocks: { $t: i18n.global.t } },
  }
}

async function openMember(id = 1) {
  const wrapper = mount(AdminDebug, mountOptions())
  await flushPromises()
  await wrapper.find('select').setValue(id)
  await flushPromises()
  return wrapper
}

const rowOf = (wrapper, name) => wrapper.findAll('.mtr-row').find(row => row.text().includes(name))
const buttonIn = (part, label) => part.findAll('button').find(button => button.text() === label)
const press = async (part, label) => {
  await buttonIn(part, label).trigger('click')
  await flushPromises()
}
// The cards of the XP, then of the level.
const cardOf = (wrapper, index) => wrapper.findAll('.pt-debug-pair section')[index]
const send = async (wrapper, index, value) => {
  await cardOf(wrapper, index).find('input').setValue(value)
  await cardOf(wrapper, index).find('button').trigger('click')
  await flushPromises()
}

describe('AdminDebugMembers', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    document.body.innerHTML = ''
    api.listUsers.mockResolvedValue(USERS)
    api.getCatalogue.mockResolvedValue({ finished_means: {}, items: TROPHIES })
    api.getMember.mockResolvedValue(memberWith())
    confirm.mockResolvedValue(true)
  })

  it('sums up the member chosen', async () => {
    const wrapper = await openMember()
    const summary = wrapper.find('.msu').text()
    for (const told of [
      'Alice',
      '@alice.login',
      '400',
      '1 / 4',
      'Encore 200 XP avant le niveau 3.',
    ]) {
      expect(summary).toContain(told)
    }
    expect(summary).not.toContain("n'est pas relié")

    api.getMember.mockResolvedValue(memberWith({ earns: false, xp: 127500, level: 50 }))
    await wrapper.find('select').setValue(2)
    await flushPromises()
    expect(wrapper.find('.msu').text()).toContain('Niveau maximum atteint.')
    expect(wrapper.find('.msu').text()).toContain("Ce compte n'est pas relié à Emby")
  })

  it('says where the XP and the level go before it gives or takes any', async () => {
    api.grantXp.mockResolvedValue({ xp: 1000, level: 4 })
    const wrapper = await openMember()
    await send(wrapper, 0, 600)
    expect(confirm).toHaveBeenCalledWith(
      expect.objectContaining({
        message: 'Ajouter 600 XP à Alice ?',
        items: [
          `XP : 400 → ${(1000).toLocaleString('fr')}`,
          'Niveau : 2 → 4',
          'Compte pour le niveau, pas pour le classement du mois.',
        ],
        variant: 'info',
      }),
    )
    expect(api.grantXp).toHaveBeenCalledExactlyOnceWith(1, 600, null)
    expect(api.getMember).toHaveBeenCalledTimes(2) // read again: the page shows what is kept

    await send(wrapper, 0, -5000)
    expect(confirm).toHaveBeenLastCalledWith(
      expect.objectContaining({
        message: `Retirer ${(5000).toLocaleString('fr')} XP à Alice ?`,
        items: expect.arrayContaining(['XP : 400 → 0', 'Niveau : 2 → 1']),
        variant: 'danger',
      }),
    )
  })

  it('says what a level does to the XP', async () => {
    api.setLevel.mockResolvedValue({ xp: 5500, level: 10 })
    const wrapper = await openMember()
    await send(wrapper, 1, 10)
    expect(confirm).toHaveBeenCalledWith(
      expect.objectContaining({
        message: 'Passer Alice au niveau 10 ?',
        items: expect.arrayContaining([
          'Niveau : 2 → 10',
          `XP : 400 → ${(5500).toLocaleString('fr')}`,
        ]),
      }),
    )
    expect(api.setLevel).toHaveBeenCalledExactlyOnceWith(1, 10)
  })

  it('leaves out what the server would refuse', async () => {
    const wrapper = await openMember()
    for (const amount of ['0', '1.5', '100001', '-100001', '']) {
      await send(wrapper, 0, amount)
      expect(cardOf(wrapper, 0).find('button').attributes('disabled'), amount).toBeDefined()
    }
  })

  it('sends nothing when the administrator changes their mind', async () => {
    confirm.mockResolvedValue(false)
    const wrapper = await openMember()
    await send(wrapper, 0, 600)
    await press(rowOf(wrapper, 'Palier 5'), 'Donner')
    await press(rowOf(wrapper, 'Palier 1'), 'Retirer')
    expect(confirm).toHaveBeenCalledTimes(3)
    for (const call of [api.grantXp, api.unlockAchievement, api.lockAchievement]) {
      expect(call).not.toHaveBeenCalled()
    }
    expect(cardOf(wrapper, 0).find('input').element.value).toBe('600')
  })

  it('says what giving a trophy does, and gives it', async () => {
    api.unlockAchievement.mockResolvedValue({ unlocked: true })
    const wrapper = await openMember()
    expect(buttonIn(rowOf(wrapper, 'Palier 1'), 'Donner').attributes('disabled')).toBeDefined()
    await press(rowOf(wrapper, 'Palier 5'), 'Donner')
    expect(confirm).toHaveBeenCalledWith(
      expect.objectContaining({
        message: 'Donner « Cinéphile » (Palier 5) à Alice ?',
        items: [
          "Il s'ajoute à son profil, daté d'aujourd'hui.",
          "Il ne rapporte pas d'XP.",
          'Il ouvre le titre « Le Projectionniste ».',
          "Le portail le lui annoncera à la prochaine vérification de ses trophées, s'il n'a pas coupé ces annonces.",
        ],
      }),
    )
    expect(api.unlockAchievement).toHaveBeenCalledExactlyOnceWith(1, 'movie_buff_5')
    expect(showToast).toHaveBeenCalledWith('« Cinéphile » (Palier 5) donné à Alice', TOAST_TYPE.OK)
  })

  it('speaks of no tier for a trophy that stands alone', async () => {
    api.unlockAchievement.mockResolvedValue({ unlocked: true })
    const wrapper = await openMember()
    const alone = wrapper.find('[data-trophy-id="secret_christmas"]')
    expect(alone.text()).not.toContain('Palier')
    expect(buttonIn(alone, 'Donner').attributes('aria-label')).toBe('Donner, Esprit de Noël')
    await press(alone, 'Donner')
    expect(confirm.mock.calls[0][0].message).toBe('Donner « Esprit de Noël » à Alice ?')
  })

  it('says that a trophy was already there, given from elsewhere meanwhile', async () => {
    api.unlockAchievement.mockResolvedValue({ unlocked: true, already: true })
    const wrapper = await openMember()
    await press(rowOf(wrapper, 'Palier 5'), 'Donner')
    expect(showToast).toHaveBeenCalledWith(
      "Alice a déjà « Cinéphile » (Palier 5) : rien n'a changé.",
      TOAST_TYPE.OK,
    )
  })

  it('says that a Master opens an avatar effect', async () => {
    const master = trophyOf('meta_master_watching', 'metaMasterWatching', { category: 'mastery' })
    api.getCatalogue.mockResolvedValue({ finished_means: {}, items: [master] })
    const wrapper = await openMember()
    await press(wrapper.find('.mtr-row'), 'Donner')
    expect(confirm.mock.calls[0][0].items).toContain("Il ouvre un effet d'avatar.")
  })

  it('asks nothing more while the member is read again: it would tell the former numbers', async () => {
    api.grantXp.mockResolvedValue({ xp: 1000, level: 4 })
    const wrapper = await openMember()
    let answer
    api.getMember.mockReturnValue(new Promise(resolve => (answer = resolve)))
    await send(wrapper, 0, 600)
    await cardOf(wrapper, 0).find('input').setValue(600)
    expect(cardOf(wrapper, 0).find('button').attributes('disabled')).toBeDefined()

    answer(memberWith({ xp: 1000, level: 4 }))
    await flushPromises()
    expect(cardOf(wrapper, 0).find('button').attributes('disabled')).toBeUndefined()
  })

  it.each(['listUsers', 'getCatalogue'])('offers to try again when %s fails', async asked => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    api[asked].mockRejectedValueOnce(new Error('http_500'))
    const wrapper = mount(AdminDebug, mountOptions())
    await flushPromises()
    expect(wrapper.text()).not.toContain('Aucun trophée ne correspond')
    await press(wrapper, 'Réessayer')
    expect(wrapper.findAll('.mtr-row')).toHaveLength(TROPHIES.length)
    expect(wrapper.findAll('option').length).toBeGreaterThan(USERS.length)
    expect(buttonIn(wrapper, 'Réessayer')).toBeUndefined()
  })

  it('announces nothing to an account that does not earn, and keeps a secret', async () => {
    api.getMember.mockResolvedValue(memberWith({ earns: false }))
    api.unlockAchievement.mockResolvedValue({ unlocked: true })
    const wrapper = await openMember()
    const secret = rowOf(wrapper, 'Esprit de Noël')
    expect(secret.text()).toContain('Pas encore obtenu')
    expect(secret.text()).not.toContain('4 / 10')
    await press(secret, 'Donner')
    expect(confirm.mock.calls[0][0].items).toEqual([
      "Il s'ajoute à son profil, daté d'aujourd'hui.",
      "Il ne rapporte pas d'XP.",
    ])
  })

  it('says what taking a trophy back does, and what comes back', async () => {
    api.lockAchievement.mockResolvedValue({ unlocked: false })
    const wrapper = await openMember()
    await press(rowOf(wrapper, 'Palier 1'), 'Retirer')
    expect(confirm).toHaveBeenLastCalledWith(
      expect.objectContaining({
        message: 'Retirer « Cinéphile » (Palier 1) à Alice ?',
        items: [
          'Sa progression repart de zéro.',
          "L'XP déjà gagnée avec ce trophée reste acquise.",
          "S'il l'affiche sur son profil (badge, titre ou effet d'avatar), il le perd.",
          'Si la condition est toujours remplie, il revient à la prochaine vérification.',
        ],
        variant: 'danger',
      }),
    )
    expect(api.lockAchievement).toHaveBeenLastCalledWith(1, 'movie_buff_1')

    await press(rowOf(wrapper, 'Complétiste'), 'Remettre à zéro')
    expect(confirm).toHaveBeenLastCalledWith(
      expect.objectContaining({
        message: 'Remettre à zéro la progression vers « Complétiste » (Palier 1) pour Alice ?',
        items: [
          'Les séries finies qui ne sont plus dans la bibliothèque sont oubliées ; seules reviennent celles dont TMDB donne les épisodes.',
          "Elle est recalculée d'après son historique à la prochaine vérification.",
        ],
      }),
    )
    expect(api.lockAchievement).toHaveBeenLastCalledWith(1, 'completionist_1')
  })

  it('hands the focus to the button left of the trophy it acted on', async () => {
    api.unlockAchievement.mockResolvedValue({ unlocked: true })
    const wrapper = await openMember()
    const give = buttonIn(rowOf(wrapper, 'Palier 5'), 'Donner')
    give.element.focus()
    const held = memberWith()
    held.items[1].unlocked = true
    api.getMember.mockResolvedValue(held)
    await give.trigger('click')
    await flushPromises()
    expect(document.activeElement).toBe(buttonIn(rowOf(wrapper, 'Palier 5'), 'Retirer').element)
  })

  it('keeps the place of the keyboard in the card of the XP, not on a trophy given before', async () => {
    api.unlockAchievement.mockResolvedValue({ unlocked: true })
    api.grantXp.mockResolvedValue({ xp: 401, level: 2 })
    const wrapper = await openMember()
    await press(rowOf(wrapper, 'Palier 5'), 'Donner')
    const card = cardOf(wrapper, 0)
    await card.find('input').setValue(1)
    card.find('button').element.focus()
    await card.find('button').trigger('click')
    await flushPromises()
    expect(document.activeElement).toBe(card.element)
  })

  it('finds a secret trophy by its name', async () => {
    const wrapper = await openMember()
    await wrapper.find('input[type="search"]').setValue('Esprit de')
    expect(wrapper.findAll('.mtr-row')).toHaveLength(1)
  })

  it('acts on the member the question named, whoever is chosen meanwhile', async () => {
    let answer
    confirm.mockReturnValue(new Promise(resolve => (answer = resolve)))
    api.unlockAchievement.mockResolvedValue({ unlocked: true })
    const wrapper = await openMember()
    await press(rowOf(wrapper, 'Palier 5'), 'Donner')
    await wrapper.find('select').setValue(2)
    answer(true)
    await flushPromises()
    expect(api.unlockAchievement).toHaveBeenCalledExactlyOnceWith(1, 'movie_buff_5')
    expect(showToast).toHaveBeenCalledWith(expect.stringContaining('donné à Alice'), TOAST_TYPE.OK)
  })

  it('lets one action through at a time, then shows what the server holds, refused or not', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    let refuse
    api.unlockAchievement.mockReturnValue(new Promise((_, reject) => (refuse = reject)))
    const wrapper = await openMember()
    await press(rowOf(wrapper, 'Palier 5'), 'Donner')
    expect(buttonIn(rowOf(wrapper, 'Palier 1'), 'Retirer').attributes('disabled')).toBeDefined()
    refuse(new Error('http_500'))
    await flushPromises()
    expect(showToast).toHaveBeenCalledWith("L'action a échoué", TOAST_TYPE.ERR)
    expect(api.getMember).toHaveBeenCalledTimes(2)
    expect(buttonIn(rowOf(wrapper, 'Palier 1'), 'Retirer').attributes('disabled')).toBeUndefined()
  })

  it('never shows what a member held before when it cannot be read again', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    api.grantXp.mockResolvedValue({ xp: 401, level: 2 })
    const wrapper = await openMember()
    api.getMember.mockRejectedValueOnce(new Error('http_500'))
    await send(wrapper, 0, 1)
    expect(wrapper.find('.msu').exists()).toBe(false)
    await wrapper.find('[role="alert"] button').trigger('click')
    await flushPromises()
    expect(wrapper.find('.msu').exists()).toBe(true)
  })
})

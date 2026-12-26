/**
 * A poll in the daily digest: what is said before anybody answers, the way from the choices
 * to the votes and back, and what never shows.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import { computed, defineComponent, h, ref } from 'vue'
import { aPoll, mountInFrench } from '@/__tests__/pollFixtures'

const apiGet = vi.fn()
const apiPost = vi.fn()
const showToast = vi.fn()
const profile = ref({ user_id: 1 })
vi.mock('@/composables/useApi', async importOriginal => ({
  ...(await importOriginal()),
  useApi: () => ({ apiGet, apiPost }),
}))
vi.mock('@/composables/useToast', () => ({ useToast: () => ({ showToast }) }))
vi.mock('@/composables/portal/useNotifications', () => ({
  useNotifications: () => ({ forgetPoll: vi.fn() }),
}))
vi.mock('@/composables/portal/usePortalAuth', () => ({ usePortalAuth: () => ({ profile }) }))

import { usePolls } from '@/composables/portal/usePolls'
import PollCard from '../PollCard.vue'

const AT_ONCE = { xp: 100, at_end: false }
const AT_END = { xp: 100, at_end: true }
const NAMELESS = { anonymous: true, names_visible: false, shows_names: false, reward: AT_END }
const open = changes => aPoll({ answered: false, answer: null, reward: AT_ONCE, ...changes })
const nowSays = list => apiGet.mockResolvedValue({ items: list })

// The card as the digest holds it: the poll it shows follows what is read again.
const Held = defineComponent({
  props: { compact: Boolean },
  setup(props) {
    const { polls } = usePolls()
    const poll = computed(() => polls.value[0])
    return () => (poll.value ? h(PollCard, { poll: poll.value, compact: props.compact }) : null)
  },
})

let wrapper
let member = 100
async function shown(poll, props) {
  profile.value = { user_id: ++member }
  await usePolls().adopt([poll])
  wrapper = mountInFrench(Held, { props })
  await flushPromises()
}
const button = name => wrapper.findAll('button').find(b => b.text().includes(name))
const press = async name => {
  await button(name).trigger('click')
  await flushPromises()
}
const text = () => wrapper.text()
const inputs = () => wrapper.findAll('.ppl-options input')

beforeEach(() => {
  vi.resetAllMocks()
  localStorage.clear()
  vi.spyOn(console, 'error').mockImplementation(() => {})
  // The end of a poll says its year in another one.
  vi.setSystemTime(new Date('2026-07-12T12:00:00Z'))
})
afterEach(() => {
  wrapper.unmount()
  vi.useRealTimers()
})

describe('before anybody answers', () => {
  it.each([
    [{}, 'voient votre nom et votre réponse', '100 XP dès votre réponse.'],
    [
      { names_visible: false, reward: AT_END },
      'les autres voient les votes, sans votre nom',
      '100 XP à la fin du sondage.',
    ],
    [
      NAMELESS,
      "jamais qui a voté quoi. Quelqu'un qui surveille le sondage quand vous répondez peut deviner votre réponse.",
      '100 XP à la fin du sondage.',
    ],
  ])('says who will see what, and when the XP comes: %o', async (settings, seen, xp) => {
    await shown(open(settings))
    expect(text()).toContain(seen)
    expect(text()).toContain(xp)
    expect(button('Voter').element.disabled).toBe(true)
  })

  it('warns, when it is anonymous, that words may betray and that it changes only from here', async () => {
    const [betray, onlyHere] = ['peut vous trahir', 'même appareil, même navigateur']
    const written = { ...NAMELESS, options: [], free_text: true, votes: [0], leading: [] }
    await shown(open(written))
    expect(text()).toContain(betray)
    expect(text()).not.toContain(onlyHere)
    wrapper.unmount()

    localStorage.setItem(`mk_poll_key_${member + 1}`, 'a'.repeat(32))
    apiPost.mockResolvedValue({ here: true, answer: { picks: [1] } })
    await shown(open({ ...NAMELESS, answered: true }))
    await press('Revenir aux choix')
    expect(text()).toContain(onlyHere)
    expect(text()).not.toContain(betray)
  })

  it('promises nothing to an account that earns none', async () => {
    await shown(open({ reward: null }))
    expect(text()).not.toContain('XP')
  })

  it('says how it ends, how many answered and who leads', async () => {
    await shown(open({ leading: [0, 1], votes: [2, 2], voters: 4 }))
    expect(wrapper.get('.ppl-when').text()).toBe("Jusqu'au mardi 14 juillet à 18:30 · 4 votes")
    expect(text()).toContain('À égalité : Comedy, Drama')
  })
})

it('says when choices come up under the finger, and when they no longer say the same', async () => {
  const told = () => wrapper.getComponent(PollCard).emitted('choices')?.length ?? 0
  await shown(open({ reward: null }))
  expect(told()).toBe(1)
  await press('Voir les votes')
  expect(told()).toBe(1)
  await press('Revenir aux choix')
  expect(told()).toBe(2)

  nowSays([open({ reward: null, options: ['Western', 'Drama'], revision: 2 })])
  await usePolls().refresh()
  await flushPromises()
  expect(told()).toBe(3)

  wrapper.unmount()
  const answered = { reward: null, answered: true, answer: { picks: [0] } }
  await shown(open(answered))
  expect(told()).toBe(0)
  nowSays([open({ ...answered, answer: null })]) // taken out by an administrator
  await usePolls().refresh()
  await flushPromises()
  expect(told()).toBe(1)
})

describe('the votes', () => {
  it('show before voting, in the same card, and the way back keeps what was picked', async () => {
    await shown(open())
    await inputs()[1].setValue(true)
    await press('Voir les votes')
    expect(wrapper.find('form').exists()).toBe(false)
    expect(wrapper.findAll('.ppl-row-votes').map(v => v.text())).toEqual([
      '2 votes · 67 %',
      '1 vote · 33 %',
    ])
    expect(document.activeElement).toBe(wrapper.get('.ppl-votes').element)

    await press('Revenir aux choix')
    expect(inputs()[1].element.checked).toBe(true)
    expect(document.activeElement).toBe(inputs()[1].element)
  })

  it('unfold their names under a bar, and stay unfolded when they are read again', async () => {
    await shown(open())
    await press('Voir les votes')
    apiGet.mockResolvedValue({ total: 2, items: [{ name: 'Alice' }, { name: 'Bob' }] })
    await press('Comedy')
    expect(apiGet).toHaveBeenCalledExactlyOnceWith('/api/portal/polls/7/answers?pick=0&page=1')
    expect(wrapper.findAll('.ppl-name').map(n => n.text())).toEqual(['Alice', 'Bob'])

    nowSays([open({ votes: [2, 2], voters: 4 })])
    await usePolls().refresh()
    await flushPromises()
    expect(button('Comedy').attributes('aria-expanded')).toBe('true')
    expect(text()).toContain('2 votes · 50 %')
  })

  it('never unfold a name when it is anonymous: only what was written', async () => {
    await shown(open({ ...NAMELESS, free_text: true, votes: [2, 1, 1], voters: 4 }))
    await press('Voir les votes')
    expect(wrapper.findAll('button.ppl-row').map(b => b.text())).toEqual([
      expect.stringContaining('Autre, à préciser'),
    ])
  })

  it('are nowhere when the answers are hidden', async () => {
    await shown(
      open({
        votes: null,
        leading: [],
        results_visible: false,
        names_visible: false,
        shows_names: false,
      }),
    )
    expect(button('Voir les votes')).toBeUndefined()
    expect(text()).toContain('seuls les administrateurs voient les votes, avec votre nom')
  })

  it('say that there are none yet', async () => {
    await shown(open({ votes: [0, 0], voters: 0, leading: [] }))
    await press('Voir les votes')
    expect(text()).toContain("Aucun vote pour l'instant.")
  })
})

describe('answering', () => {
  it('goes to the votes, marks one, and says what it paid', async () => {
    await shown(open())
    await inputs()[1].setValue(true)
    apiPost.mockResolvedValue({ ok: true, xp: 200 })
    nowSays([
      open({ answered: true, answer: { picks: [1] }, votes: [2, 2], voters: 4, reward: null }),
    ])
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(wrapper.get('[role="status"]').text()).toBe('Votre vote est enregistré. +200 XP')
    expect(wrapper.get('.ppl-votes').element).toBe(document.activeElement)
    expect(wrapper.findAll('.ppl-row')[1].text()).toContain('votre vote')
  })

  it('says again when the XP comes, once the choices left for the votes', async () => {
    await shown(open(NAMELESS))
    await inputs()[0].setValue(true)
    apiPost.mockResolvedValue({ ok: true, xp: 0 })
    nowSays([open({ ...NAMELESS, answered: true })])
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(wrapper.get('[role="status"]').text()).toBe(
      'Votre vote est enregistré. 100 XP vous attendent à la fin du sondage.',
    )
  })

  it('stays on the answer when the votes are hidden, and lets it be changed', async () => {
    const hidden = {
      votes: null,
      leading: [],
      results_visible: false,
      names_visible: false,
      reward: AT_END,
    }
    await shown(open(hidden))
    await inputs()[0].setValue(true)
    apiPost.mockResolvedValue({ ok: true, xp: 0 })
    nowSays([open({ ...hidden, answered: true, answer: { picks: [0] } })])
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(wrapper.get('[role="status"]').text()).toBe('Votre vote est enregistré.')
    expect(text()).toContain('100 XP vous attendent à la fin du sondage.')
    expect(button('Changer mon vote').element.disabled).toBe(true)
    await inputs()[1].setValue(true)
    expect(button('Changer mon vote').element.disabled).toBe(false)
  })

  it('loses nothing when it fails, and says so', async () => {
    await shown(open({ free_text: true }))
    await inputs()[2].setValue(true)
    expect(button('Voter').element.disabled).toBe(true)
    await wrapper.get('textarea').setValue('A western')
    apiPost.mockRejectedValue(new Error('http_502'))
    nowSays([open({ free_text: true })])
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(wrapper.get('[role="status"]').text()).toBe("Votre réponse n'est pas partie. Réessayez.")
    expect(wrapper.get('textarea').element.value).toBe('A western')

    apiGet.mockRejectedValue(new Error('http_502'))
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(wrapper.get('[role="status"]').text()).toContain('On ne sait pas')
  })

  it('sends one answer however many times it is pressed', async () => {
    await shown(open())
    await inputs()[0].setValue(true)
    apiPost.mockReturnValue(new Promise(() => {}))
    await wrapper.get('form').trigger('submit')
    await wrapper.get('form').trigger('submit')
    expect(apiPost).toHaveBeenCalledOnce()
  })

  it('says that the poll is over even when its card leaves', async () => {
    await shown(open())
    await inputs()[0].setValue(true)
    apiPost.mockRejectedValue(new Error('poll_over'))
    nowSays([])
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(showToast).toHaveBeenCalledExactlyOnceWith('Ce sondage est terminé.', 'err')
    expect(wrapper.find('.ppl').exists()).toBe(false)
  })
})

it('leaves the focus on « Other » when the keyboard walks along the answers', async () => {
  await shown(open({ free_text: true }))
  inputs()[2].element.focus()
  await inputs()[2].setValue(true)
  await flushPromises()
  expect(wrapper.find('textarea').exists()).toBe(true)
  expect(document.activeElement).toBe(inputs()[2].element)
})

it('takes the focus when a notification is about it, whichever comes first', async () => {
  const { pointAt } = usePolls()
  pointAt('7')
  await shown(open())
  expect(document.activeElement.textContent.trim()).toBe('Which movie?')

  document.activeElement.blur()
  pointAt(8)
  await flushPromises()
  expect(document.activeElement).toBe(document.body)
  pointAt(7)
  await flushPromises()
  expect(document.activeElement.textContent.trim()).toBe('Which movie?')
})

describe('an answer in place', () => {
  it('given on another device counts, and has no button here', async () => {
    await shown(open({ ...NAMELESS, answered: true }))
    expect(text()).toContain("Elle se change seulement là où vous l'avez donnée")
    expect(wrapper.find('.ppl-votes').exists()).toBe(true)
    expect(button('Revenir aux choix')).toBeUndefined()
    expect(text()).not.toContain('votre vote')
  })

  it('taken out by an administrator may be given again', async () => {
    await shown(
      open({ options: [], free_text: true, votes: [0], voters: 0, answered: true, reward: null }),
    )
    expect(text()).toContain('Un administrateur a retiré votre réponse')
    expect(wrapper.find('textarea').exists()).toBe(true)
  })

  it('of a poll that is over cannot be changed', async () => {
    await shown(open({ open: false, answered: true, answer: { picks: [0] }, reward: null }))
    expect(wrapper.get('.ppl-meta').text()).toContain('Résultat')
    expect(wrapper.get('.ppl-when').text()).toContain('Terminé le mardi 14 juillet')
    expect(wrapper.findAll('.ppl-row')[0].text()).toContain('votre vote')
    expect(button('Revenir')).toBeUndefined()
  })
})

describe('the compact view', () => {
  it('votes at a touch, and only at a new one', async () => {
    await shown(open(), { compact: true })
    expect(text()).toContain('voient votre nom et votre réponse')
    expect(wrapper.find('input').exists()).toBe(false)
    apiPost.mockResolvedValue({ ok: true, xp: 0 })
    nowSays([open({ answered: true, answer: { picks: [1] } })])
    await press('Drama')
    expect(apiPost.mock.calls[0][1].picks).toEqual([1])
    await press('Revenir aux choix')
    expect(button('Drama').attributes('aria-pressed')).toBe('true')
    await press('Drama')
    expect(apiPost).toHaveBeenCalledOnce()
    await press('Comedy')
    expect(apiPost.mock.calls[1][1].picks).toEqual([0])
    expect(wrapper.find('.ppl-votes').exists()).toBe(true) // back to the votes, as after the first
  })

  it('lights what was voted, never what was only picked in the other view', async () => {
    await shown(open({ answered: true, answer: { picks: [0] } }), { compact: false })
    await press('Revenir aux choix')
    await inputs()[1].setValue(true)
    await wrapper.setProps({ compact: true })
    expect(button('Comedy').attributes('aria-pressed')).toBe('true')
    expect(button('Drama').attributes('aria-pressed')).toBe('false')
  })

  it('keeps an answer that failed lit under what it says, and no longer once reopened', async () => {
    await shown(open(), { compact: true })
    apiPost.mockRejectedValue(new Error('http_502'))
    nowSays([open()])
    await press('Drama')
    expect(wrapper.get('[role="status"]').text()).toContain('Réessayez')
    expect(button('Drama').attributes('aria-pressed')).toBe('true')

    wrapper.unmount()
    wrapper = mountInFrench(Held, { props: { compact: true } })
    expect(button('Drama').attributes('aria-pressed')).toBe('false')
    await press('Drama')
    expect(apiPost).toHaveBeenCalledTimes(2)
  })

  it('takes no other touch while an answer is on its way', async () => {
    await shown(open(), { compact: true })
    apiPost.mockReturnValue(new Promise(() => {}))
    await press('Comedy')
    await press('Drama')
    expect(apiPost).toHaveBeenCalledOnce()
    expect(button('Comedy').attributes('aria-pressed')).toBe('true')
    expect(button('Drama').attributes('aria-pressed')).toBe('false')
  })

  it('waits for the words of « Other » before it sends', async () => {
    await shown(open({ free_text: true }), { compact: true })
    await press('Autre, à préciser')
    expect(apiPost).not.toHaveBeenCalled()
    expect(document.activeElement).toBe(wrapper.get('textarea').element)
    await wrapper.get('textarea').setValue('A western')
    expect(button('Voter').element.disabled).toBe(false)
  })

  it('keeps boxes to tick when several answers go together', async () => {
    await shown(open({ multiple: true }), { compact: true })
    await inputs()[0].setValue(true)
    await inputs()[1].setValue(true)
    expect(apiPost).not.toHaveBeenCalled()
    expect(inputs().every(input => input.element.checked)).toBe(true)
  })
})

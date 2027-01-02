/**
 * The smileys of a news item: the thumb in its corner, the others behind an arrow, which one is
 * the reader's, where the keyboard goes, what a screen reader hears, and what is left once over.
 */
import { afterEach, describe, expect, it } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import { mountInFrench } from '@/__tests__/pollFixtures'
import NewsReactions from '../NewsReactions.vue'

let wrapper
const shown = (reactions, { props, ...options } = {}) =>
  (wrapper = mountInFrench(NewsReactions, { props: { reactions, ...props }, ...options }))
async function now(counts, mine = null) {
  await wrapper.setProps({ reactions: { counts, mine } })
  await flushPromises()
}

const nameOf = button => button.attributes('aria-label')
const names = () => wrapper.findAll('button').map(nameOf)
const pressed = () => wrapper.findAll('[aria-pressed="true"]').map(nameOf)
const button = name => wrapper.findAll('button').find(one => nameOf(one).startsWith(name))
const arrow = () => wrapper.get('[aria-expanded]')
const isOpen = () => arrow().attributes('aria-expanded') === 'true'
const heard = () => wrapper.get('[role="status"]').text()
const focused = () => document.activeElement.getAttribute('aria-label')
/** A click as a browser sends it: how many at that place (`detail`), none from the keyboard. */
function click(
  name,
  at,
  detail = 1,
  clientX = 50 * names().findIndex(one => one.startsWith(name)),
) {
  const event = new MouseEvent('click', { bubbles: true, cancelable: true, detail, clientX })
  Object.defineProperty(event, 'timeStamp', { value: at })
  button(name).element.dispatchEvent(event)
}

describe('NewsReactions.vue', () => {
  afterEach(() => wrapper?.unmount())

  it('shows the thumb and its count, and keeps the five others behind the arrow', async () => {
    shown({ counts: { like: 1, party: 1234 }, mine: null })
    expect(wrapper.get('[role="group"]').attributes('aria-label')).toBe('Réagir à cette actualité')
    expect(names()).toEqual(["J'aime : 1 réaction", 'Plus de réactions'])
    expect(isOpen()).toBe(false)
    expect(heard()).toBe('')

    await arrow().trigger('click')
    // What the arrow shows comes right after it.
    expect(names()).toEqual([
      "J'aime : 1 réaction",
      'Moins de réactions',
      "J'adore : aucune réaction",
      'Drôle : aucune réaction',
      'Surprenant : aucune réaction',
      'Triste : aucune réaction',
      expect.stringMatching(/^Bravo : 1.234 réactions$/),
    ])
    expect(isOpen()).toBe(true)
    expect(wrapper.findAll('.nsm-count')).toHaveLength(2)

    await arrow().trigger('click')
    expect(names()).toEqual(["J'aime : 1 réaction", 'Plus de réactions'])
  })

  it('takes the thumb at once, and takes it back, without opening anything', async () => {
    shown({ counts: {}, mine: null })
    await button("J'aime").trigger('click')
    await now({ like: 1 }, 'like')
    expect(pressed()).toEqual(["J'aime : 1 réaction"])
    expect(isOpen()).toBe(false)
    await button("J'aime").trigger('click')
    expect(wrapper.emitted('react')).toEqual([['like'], [null]])
  })

  it('takes a double click for one, whatever the server answered meanwhile', async () => {
    shown({ counts: {}, mine: null })
    click("J'aime", 1000)
    await now({ like: 1 }, 'like')
    click("J'aime", 1200, 2)
    click("J'aime", 1400, 3)
    expect(wrapper.emitted('react')).toEqual([['like']])
    click("J'aime", 2500)
    expect(wrapper.emitted('react')).toEqual([['like'], [null]])
  })

  it('takes a double tap for one too: some browsers do not count the taps', async () => {
    shown({ counts: {}, mine: null })
    click("J'aime", 1000)
    await now({ like: 1 }, 'like')
    click("J'aime", 1300)
    expect(wrapper.emitted('react')).toEqual([['like']])
    click("J'aime", 2000)
    expect(wrapper.emitted('react')).toEqual([['like'], [null]])
  })

  it('never lets the second half of a double click fall on what the first one moved there', async () => {
    shown({ counts: { party: 1 }, mine: 'party' })
    await arrow().trigger('click')
    click('Bravo', 1000, 1, 70)
    await now({}, null)
    click("J'adore", 1200, 2, 70)
    click("J'adore", 2000, 3, 70)
    expect(wrapper.emitted('react')).toEqual([[null]])
  })

  it('nor the second half of a double tap on the arrow, were the page to scroll in between', async () => {
    shown({ counts: {}, mine: null })
    click('Plus de réactions', 1000, 1, 70)
    await flushPromises()
    click('Drôle', 1180, 1, 84)
    expect(wrapper.emitted('react')).toBeUndefined()
    // Anywhere else, it is meant.
    click('Drôle', 1400, 1, 150)
    expect(wrapper.emitted('react')).toEqual([['laugh']])
  })

  it('takes two smileys pressed one after the other, and each key pressed', async () => {
    shown({ counts: {}, mine: null })
    await arrow().trigger('click')
    click("J'aime", 1000)
    click('Triste', 1300)
    click('Triste', 1350, 0)
    expect(wrapper.emitted('react')).toEqual([['like'], ['sad'], ['sad']])
  })

  it('always shows the one of the reader, beside the thumb, and only once', async () => {
    shown({ counts: { like: 2, sad: 1 }, mine: 'sad' })
    expect(names()).toEqual(["J'aime : 2 réactions", 'Triste : 1 réaction', 'Plus de réactions'])
    expect(pressed()).toEqual(['Triste : 1 réaction'])

    await arrow().trigger('click')
    expect(names()).toHaveLength(7)
    expect(names().filter(name => name.startsWith('Triste'))).toHaveLength(1)
    await button('Triste').trigger('click')
    expect(wrapper.emitted('react')).toEqual([[null]])
  })

  it('folds on the smiley chosen once the server kept it, with the keyboard on it', async () => {
    shown({ counts: {}, mine: null })
    await arrow().trigger('click')
    button('Drôle').element.focus()
    await button('Drôle').trigger('click')
    expect(isOpen()).toBe(true)

    await now({ laugh: 1 }, 'laugh')
    expect(names()).toEqual(["J'aime : aucune réaction", 'Drôle : 1 réaction', 'Plus de réactions'])
    expect(heard()).toBe('Votre réaction est enregistrée : Drôle.')
    expect(focused()).toBe('Drôle : 1 réaction')
  })

  it('stays open on a refusal, the keyboard where it was', async () => {
    shown({ counts: { love: 1 }, mine: null })
    await arrow().trigger('click')
    button("J'adore").element.focus()
    await now({ love: 1 }, null)
    expect(isOpen()).toBe(true)
    expect(focused()).toBe("J'adore : 1 réaction")
  })

  it('leaves the keyboard on the arrow when the one taken back goes behind it', async () => {
    shown({ counts: { party: 1 }, mine: 'party' })
    button('Bravo').element.focus()
    await now({}, null)
    expect(names()).toEqual(["J'aime : aucune réaction", 'Plus de réactions'])
    expect(focused()).toBe('Plus de réactions')
    expect(heard()).toBe('Votre réaction est retirée.')
  })

  it('follows the one taken back among the others when they are open', async () => {
    shown({ counts: { party: 1 }, mine: 'party' })
    await arrow().trigger('click')
    button('Bravo').element.focus()
    await now({}, null)
    expect(isOpen()).toBe(true)
    expect(focused()).toBe('Bravo : aucune réaction')
  })

  it('never takes the keyboard from elsewhere', async () => {
    shown({ counts: {}, mine: null })
    await now({ love: 1 }, 'love')
    expect(document.activeElement).toBe(document.body)
  })

  it('leaves « Read more » on its left, with or without smileys', async () => {
    const slots = { default: '<button aria-label="Lire la suite" />' }
    shown({ counts: {}, mine: null }, { slots })
    expect(names()).toEqual(['Lire la suite', "J'aime : aucune réaction", 'Plus de réactions'])
    await wrapper.setProps({ reactions: null })
    expect(names()).toEqual(['Lire la suite'])
    expect(wrapper.find('.nre').exists()).toBe(false)
  })

  it('only counts them once the item is over', async () => {
    shown({ counts: { wow: 2, like: 1 }, mine: 'wow' }, { props: { over: true } })
    expect(wrapper.findAll('button')).toHaveLength(0)
    expect(wrapper.get('ul').attributes('aria-label')).toBe('Réactions')
    expect(wrapper.findAll('li').map(item => item.get('.sr-only').text())).toEqual([
      "J'aime : 1 réaction",
      'Surprenant : 2 réactions',
    ])
    expect(wrapper.findAll('.nsm-pill--mine')).toHaveLength(1)
    // Nobody reacted: no empty list to read out.
    await now({})
    expect(wrapper.find('ul').exists()).toBe(false)
  })
})

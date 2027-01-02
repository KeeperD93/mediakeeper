/**
 * The smileys under a news item: what is counted, which one is the reader's, what a screen
 * reader hears, and what is left once the item is over.
 */
import { afterEach, describe, expect, it } from 'vitest'
import { mountInFrench } from '@/__tests__/pollFixtures'
import NewsReactions from '../NewsReactions.vue'

let wrapper
const shown = props => (wrapper = mountInFrench(NewsReactions, { props }))
const buttons = () => wrapper.findAll('button')
const heard = () => wrapper.get('[role="status"]').text()

describe('NewsReactions.vue', () => {
  afterEach(() => wrapper?.unmount())

  it('offers the six smileys, counts them and says which one is the reader’s', () => {
    shown({ reactions: { counts: { like: 1, party: 1234 }, mine: 'party' } })
    expect(wrapper.get('[role="group"]').attributes('aria-label')).toBe('Réagir à cette actualité')
    expect(buttons().map(button => button.attributes('aria-label'))).toEqual([
      "J'aime : 1 réaction",
      "J'adore : aucune réaction",
      'Drôle : aucune réaction',
      'Surprenant : aucune réaction',
      'Triste : aucune réaction',
      expect.stringMatching(/^Bravo : 1.234 réactions$/),
    ])
    expect(buttons().map(button => button.attributes('aria-pressed'))).toEqual([
      ...Array(5).fill('false'),
      'true',
    ])
    expect(wrapper.findAll('.nre-count')).toHaveLength(2)
    expect(heard()).toBe('')
  })

  it('asks for the smiley pressed, or for none when it is already the reader’s', async () => {
    shown({ reactions: { counts: { love: 1 }, mine: 'love' } })
    await buttons()[0].trigger('click')
    await buttons()[1].trigger('click')
    expect(wrapper.emitted('react')).toEqual([['like'], [null]])
  })

  it('says it once the server kept it, and keeps the keyboard where it was', async () => {
    shown({ reactions: { counts: {}, mine: null } })
    const button = buttons()[2].element
    button.focus()
    await wrapper.setProps({ reactions: { counts: {}, mine: null, busy: true } })
    expect(buttons()[2].attributes()).toMatchObject({ 'aria-disabled': 'true' })
    expect(buttons()[2].attributes('disabled')).toBeUndefined()

    await wrapper.setProps({ reactions: { counts: { laugh: 1 }, mine: 'laugh' } })
    expect(heard()).toBe('Votre réaction est enregistrée : Drôle.')
    expect(document.activeElement).toBe(button)
    await wrapper.setProps({ reactions: { counts: {}, mine: null } })
    expect(heard()).toBe('Votre réaction est retirée.')
  })

  it('only counts them once the item is over', () => {
    shown({ reactions: { counts: { wow: 2, like: 1 }, mine: 'wow' }, over: true })
    expect(buttons()).toHaveLength(0)
    expect(wrapper.findAll('li').map(item => item.get('.sr-only').text())).toEqual([
      "J'aime : 1 réaction",
      'Surprenant : 2 réactions',
    ])
  })
})

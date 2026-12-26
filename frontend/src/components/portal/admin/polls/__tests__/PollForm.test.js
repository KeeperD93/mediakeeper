/** The window a poll is written in: a named dialog, linked boxes, and what the members will read. */
import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import { nextTick } from 'vue'
import { aPoll, mountInFrench } from '@/__tests__/pollFixtures'

vi.mock('@/composables/useConfirm', () => ({ useConfirm: () => vi.fn() }))

import PollForm from '../PollForm.vue'

const audiences = { everyone: 12, staff: 3, admins: 1, moderators: 0 }
let wrapper
const opened = props => {
  wrapper = mountInFrench(PollForm, { props: { audiences, ...props } })
}
afterEach(() => wrapper.unmount())

const named = name => wrapper.findAll('label').find(label => label.text().startsWith(name))
const control = name => wrapper.get(`#${named(name).element.control.id}`)
const box = name => named(name).get('input')
const send = () => wrapper.get('.pt-btn--primary')
const told = () => wrapper.get('.apf-preview').text()

describe('the window', () => {
  it('names itself and each of its fields', () => {
    opened()
    const dialog = wrapper.get('[role="dialog"]')
    expect(document.getElementById(dialog.attributes('aria-labelledby')).textContent.trim()).toBe(
      'Créer un sondage',
    )
    for (const field of wrapper.element.ownerDocument.querySelectorAll('input, textarea, select')) {
      expect(field.labels.length || field.getAttribute('aria-label'), field.outerHTML).toBeTruthy()
    }
  })

  it('takes the focus, loops Tab, closes on Escape and gives the focus back', async () => {
    const opener = document.createElement('button')
    document.body.append(opener)
    opener.focus()
    opened()
    await flushPromises()
    const press = key =>
      document.activeElement.dispatchEvent(
        new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true }),
      )
    expect(document.activeElement).toBe(wrapper.get('[role="dialog"]').element)
    wrapper.findAll('.pt-popup-footer button')[0].element.focus()
    press('Tab') // the button to launch it is off: nothing is written yet
    expect(document.activeElement).toBe(wrapper.get('.pt-popup-close').element)
    press('Escape')
    await flushPromises()
    expect(wrapper.emitted('close')).toHaveLength(1)
    wrapper.unmount()
    await nextTick()
    expect(document.activeElement).toBe(opener)
    opener.remove()
  })

  it('neither closes nor sends while a save is running', async () => {
    opened({ busy: true })
    await wrapper.get('.pt-popup-overlay').trigger('click')
    expect(wrapper.emitted('close')).toBeUndefined()
    expect(send().element.disabled).toBe(true)
  })
})

describe('the answers', () => {
  it('asks for two of them, or for none when the members write', async () => {
    opened()
    await control('Question').setValue('Which movie?')
    expect(send().element.disabled).toBe(true)
    await box('Ils écrivent').setValue()
    expect(send().element.disabled).toBe(false)
    expect(wrapper.find('.apo').exists()).toBe(false)
    await send().trigger('click')
    expect(wrapper.emitted('submit')[0][0]).toMatchObject({ options: [], free_text: true })
  })

  it('takes out the one asked, and the focus stays in the list', async () => {
    opened({ poll: aPoll({ options: ['One', 'Two', 'Three'] }) })
    await wrapper.get('[aria-label="Retirer la réponse 2"]').trigger('click')
    await nextTick()
    const values = wrapper.findAll('.apo-input').map(input => input.element.value)
    expect(values).toEqual(['One', 'Three'])
    expect(document.activeElement.value).toBe('Three')
    expect(wrapper.get('[aria-label="Retirer la réponse 1"]').element.disabled).toBe(true)
  })

  it('adds up to ten, the new one under the keyboard', async () => {
    opened({ poll: aPoll({ options: Array.from({ length: 9 }, (_, n) => `Movie ${n}`) }) })
    const add = () => wrapper.findAll('button').find(b => b.text().includes('Ajouter une réponse'))
    await add().trigger('click')
    await nextTick()
    expect(document.activeElement.getAttribute('aria-label')).toBe('Réponse 10')
    expect(add()).toBeUndefined()
  })
})

describe('the settings', () => {
  it('shows only the boxes that mean something together', async () => {
    opened()
    expect(named('Ils voient aussi')).toBeTruthy()
    await box('Anonyme').setValue(true)
    expect(named('Ils voient aussi')).toBeUndefined()
    await box('Les membres voient').setValue(false)
    expect(named('Résultat montré')).toBeUndefined()
  })

  it('shows the members the words they will read, and when their XP comes', async () => {
    opened()
    expect(told()).toContain('voient votre nom et votre réponse')
    expect(told()).not.toContain('peut deviner')
    expect(told()).toContain('100 XP dès votre réponse.')
    await box('Anonyme').setValue(true)
    expect(told()).toContain(
      "jamais qui a voté quoi. Quelqu'un qui surveille le sondage quand vous répondez peut deviner",
    )
    expect(told()).toContain('100 XP à la fin du sondage.')
    await control('Qui peut répondre').setValue('staff')
    expect(told()).not.toContain('XP')
    expect(wrapper.text()).toContain('Sans XP')
  })

  it('warns when an anonymous vote hides nothing, or when nobody is asked', async () => {
    opened()
    const warning = () => wrapper.find('.apg-warning')
    await control('Qui peut répondre').setValue('admins')
    expect(warning().exists()).toBe(false)
    await box('Anonyme').setValue(true)
    expect(warning().text()).toContain('1 personne seulement')
    await control('Qui peut répondre').setValue('moderators')
    expect(warning().text()).toContain('personne ne verra ce sondage')
  })
})

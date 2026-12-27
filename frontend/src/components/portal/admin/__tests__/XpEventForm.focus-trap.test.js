/**
 * The bonus form as a window (keyboard, names of its fields) and the actions it offers:
 * only those that pay, plus the ones an older bonus still holds, said to pay nothing.
 */
import { describe, it, expect, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { nextTick, ref } from 'vue'

vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: key => key }) }))

import XpEventForm from '@/components/portal/admin/AdminXpEvents/XpEventForm.vue'

const PAYING = [
  'achievement_unlocked',
  'watch_movie',
  'watch_episode',
  'daily_login',
  'request_created',
]

function openForm({ actions = [], libraries = [], ...props } = {}) {
  const selectedActions = ref(actions)
  const wrapper = mount(XpEventForm, {
    props: {
      form: {
        name: 'Test Boost',
        description: '',
        multiplier: 2,
        starts_at: '',
        ends_at: '',
        enabled: true,
      },
      selectedActions: actions,
      'onUpdate:selectedActions': value => {
        selectedActions.value = value
        wrapper.setProps({ selectedActions: value })
      },
      selectedLibraries: [],
      libraries,
      canSave: true,
      ...props,
    },
    attachTo: document.body,
  })
  return { wrapper, selectedActions }
}
const press = key =>
  document.activeElement.dispatchEvent(
    new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true }),
  )
const offered = wrapper =>
  wrapper.findAll('.pt-action-row input[value]').map(box => box.element.value)

describe('XpEventForm, the actions', () => {
  it('offers exactly the actions that pay', () => {
    const { wrapper } = openForm()
    expect(offered(wrapper)).toEqual(PAYING)
    expect(wrapper.find('.pt-action-note').exists()).toBe(false)
    // By its name alone: « Film regardé », without the « watch_movie » of the code.
    const film = wrapper.get('input[value="watch_movie"]').element.closest('label')
    expect(film.textContent.trim()).toBe('portal.admin.xpEvents.actions.watch_movie')
    wrapper.unmount()
  })

  it('keeps an action that pays nothing readable, then out once unchecked', async () => {
    const { wrapper, selectedActions } = openForm({ actions: ['event_created', 'watch_movie'] })
    const box = wrapper.get('input[value="event_created"]')
    expect(box.element.checked).toBe(true)
    expect(wrapper.findAll('.pt-action-note').map(n => n.text())).toEqual([
      'portal.admin.xpEvents.paysNothing',
    ])

    await box.setValue(false)

    expect(selectedActions.value).toEqual(['watch_movie'])
    // Still there: the box under the keyboard does not vanish.
    expect(wrapper.get('input[value="event_created"]').element.checked).toBe(false)
    wrapper.unmount()
  })

  it('keeps "every action" checked when it is clicked again', async () => {
    const { wrapper } = openForm()
    const all = wrapper.get('.pt-action-row--all input')
    await all.setValue(false)
    expect(all.element.checked).toBe(true)
    wrapper.unmount()
  })
})

describe('XpEventForm, the window', () => {
  it('switches the bonus off from the words of its switch', async () => {
    const { wrapper } = openForm()
    expect(wrapper.get('[role="switch"]').attributes('aria-checked')).toBe('true')
    await wrapper.get('.pt-switch-row').trigger('click')
    expect(wrapper.props('form').enabled).toBe(false)
    wrapper.unmount()
  })

  it('names itself and every one of its fields', () => {
    const { wrapper } = openForm({ libraries: [{ id: 'lib-films', name: 'Films' }] })
    const dialog = wrapper.get('[role="dialog"]')
    expect(dialog.attributes('aria-modal')).toBe('true')
    expect(document.getElementById(dialog.attributes('aria-labelledby')).textContent).toContain(
      'portal.admin.xpEvents.createTitle',
    )
    for (const field of wrapper.element.ownerDocument.querySelectorAll('input, textarea')) {
      expect(field.labels.length, field.outerHTML).toBeGreaterThan(0)
    }
    const groups = wrapper.findAll('[role="group"]')
    expect(
      groups.map(g => document.getElementById(g.attributes('aria-labelledby')).textContent.trim()),
    ).toEqual(['portal.admin.xpEvents.actionFilter', 'portal.admin.xpEvents.libraries'])
    wrapper.unmount()
  })

  it('takes the focus, loops Tab, closes on Escape and gives the focus back', async () => {
    const opener = document.createElement('button')
    document.body.append(opener)
    opener.focus()
    const { wrapper } = openForm()
    await flushPromises()
    expect(document.activeElement).toBe(wrapper.get('[role="dialog"]').element)

    const buttons = wrapper.findAll('button')
    buttons.at(-1).element.focus()
    press('Tab')
    expect(document.activeElement).toBe(buttons[0].element)

    press('Escape')
    expect(wrapper.emitted('close')).toHaveLength(1)

    wrapper.unmount()
    await nextTick()
    expect(document.activeElement).toBe(opener)
    opener.remove()
  })

  it('stays open while a save is running', async () => {
    const { wrapper } = openForm({ busy: true })
    await flushPromises()
    press('Escape')
    await wrapper.get('.pt-popup-overlay').trigger('click')
    expect(wrapper.emitted('close')).toBeUndefined()
    expect(wrapper.get('.pt-btn--primary').element.disabled).toBe(true)
    wrapper.unmount()
  })
})

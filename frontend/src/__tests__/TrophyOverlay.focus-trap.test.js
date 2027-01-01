/** The trophy wall holds the keyboard while it is open, and gives it back. */
import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import i18n from '@/i18n'
import TrophyOverlay from '@/components/portal/profile/TrophyOverlay.vue'
import { isKeyboardTrapped } from '@/composables/useFocusTrap'

let wrapper
let opener

beforeEach(() => {
  opener = document.body.appendChild(document.createElement('button'))
  opener.focus()
})
afterEach(() => {
  wrapper.unmount()
  opener.remove()
})

function wall(modelValue) {
  wrapper = mount(TrophyOverlay, {
    attachTo: document.body,
    props: {
      modelValue,
      categoriesWithStats: [],
      filteredTrophies: [],
      iconMap: {},
      'onUpdate:modelValue': open => wrapper.setProps({ modelValue: open }),
    },
    global: { plugins: [i18n] },
  })
  return flushPromises()
}

describe('TrophyOverlay, the keyboard', () => {
  it('goes to the wall as it opens, which says its name', async () => {
    await wall(false)
    expect(isKeyboardTrapped()).toBe(false)

    await wrapper.setProps({ modelValue: true })
    await flushPromises()

    const dialog = wrapper.get('[role="dialog"][aria-modal="true"]')
    expect(document.activeElement).toBe(dialog.element)
    const name = document.getElementById(dialog.attributes('aria-labelledby'))
    expect(name.textContent).toBe('portal.profile.trophies')
    expect(isKeyboardTrapped()).toBe(true)
  })

  it('leaves with Escape, back to where it was', async () => {
    await wall(true)

    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
    await flushPromises()

    expect(wrapper.find('.ta-panel').exists()).toBe(false)
    expect(document.activeElement).toBe(opener)
    expect(isKeyboardTrapped()).toBe(false)
  })

  it('has a close button with a name', async () => {
    await wall(true)
    const close = wrapper.get('button[aria-label="common.close"]')

    await close.trigger('click')

    expect(wrapper.find('[role="dialog"]').exists()).toBe(false)
  })
})

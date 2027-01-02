/** The news form as a window: the keyboard stays in it, and every field has a name. */
import { describe, it, expect } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { nextTick } from 'vue'

import AdminNewsForm from '@/components/portal/admin/AdminNewsForm.vue'
import i18n from '@/i18n'

const openForm = props =>
  mount(AdminNewsForm, { props, global: { plugins: [i18n] }, attachTo: document.body })
const press = (key, options) =>
  document.activeElement.dispatchEvent(
    new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true, ...options }),
  )

describe('AdminNewsForm, the window', () => {
  it('names itself and every one of its fields', async () => {
    const form = openForm()
    await flushPromises()
    const dialog = form.get('[role="dialog"]')
    expect(dialog.attributes('aria-modal')).toBe('true')
    expect(document.getElementById(dialog.attributes('aria-labelledby')).tagName).toBe('H2')
    const fields = form.findAll('input, .pt-news-type, [role="switch"]')
    expect(fields).toHaveLength(7)
    for (const field of fields) expect(field.element.labels, field.html()).toHaveLength(1)
    const text = form.get('[contenteditable="true"]')
    expect(text.attributes('role')).toBe('textbox')
    expect(document.getElementById(text.attributes('aria-labelledby')).textContent).toContain(
      'portal.news.content',
    )
    form.unmount()
  })

  it('takes the focus, loops Tab, closes on Escape and gives the focus back', async () => {
    const opener = document.createElement('button')
    document.body.append(opener)
    opener.focus()
    const form = openForm({ initial: { title: 'Test news' }, editingId: 1 })
    await flushPromises()
    expect(document.activeElement).toBe(form.get('[role="dialog"]').element)

    const buttons = form.findAll('button')
    buttons.at(-1).element.focus()
    press('Tab')
    expect(document.activeElement).toBe(buttons[0].element)
    press('Tab', { shiftKey: true })
    expect(document.activeElement).toBe(buttons.at(-1).element)

    press('Escape')
    expect(form.emitted('close')).toHaveLength(1)
    form.unmount()
    await nextTick()
    expect(document.activeElement).toBe(opener)
    opener.remove()
  })

  it('stays open on Escape while a save is running', async () => {
    const form = openForm({ busy: true })
    await flushPromises()
    press('Escape')
    expect(form.emitted('close')).toBeUndefined()
    form.unmount()
  })

  it('says why a save was refused outside the part that scrolls', () => {
    const form = openForm({ errorMessage: 'Test refusal' })
    expect(form.get('[role="alert"]').text()).toBe('Test refusal')
    expect(form.get('.pt-popup-body').find('[role="alert"]').exists()).toBe(false)
    form.unmount()
  })
})

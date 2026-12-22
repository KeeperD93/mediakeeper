/** The window that schedules a watch party: keyboard, names, and a refusal that is said. */
import { beforeEach, describe, it, expect, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { ref } from 'vue'

const { createParty, showToast } = vi.hoisted(() => ({ createParty: vi.fn(), showToast: vi.fn() }))
vi.mock('@/composables/useToast', () => ({ useToast: () => ({ showToast }) }))
vi.mock('@/composables/portal/usePortalEvents', () => ({
  usePortalEvents: () => ({
    parties: ref([]),
    fetchParties: vi.fn(),
    createParty,
    joinParty: vi.fn(),
  }),
}))

import PortalParties from '@/views/portal/PortalParties.vue'
import i18n from '@/i18n'

const press = key =>
  document.activeElement.dispatchEvent(
    new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true }),
  )
async function openWindow() {
  const page = mount(PortalParties, { global: { plugins: [i18n] }, attachTo: document.body })
  const opener = page.get('.pt-parties-header button')
  opener.element.focus()
  await opener.trigger('click')
  await flushPromises()
  return { page, opener }
}

beforeEach(() => vi.clearAllMocks())

describe('PortalParties, the window', () => {
  it('takes the keyboard, names its fields, and gives the keyboard back on Escape', async () => {
    const { page, opener } = await openWindow()
    const dialog = page.get('[role="dialog"]')
    expect(document.activeElement).toBe(dialog.element)
    expect(document.getElementById(dialog.attributes('aria-labelledby')).tagName).toBe('H2')
    for (const field of dialog.findAll('input')) expect(field.element.labels).toHaveLength(1)

    press('Escape')
    await flushPromises()

    expect(page.find('[role="dialog"]').exists()).toBe(false)
    expect(document.activeElement).toBe(opener.element)
    page.unmount()
  })

  it('waits for a date, then stays open and says so when the server refuses', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    createParty.mockRejectedValue(new Error('http_500'))
    const { page } = await openWindow()
    const save = () => page.get('.pt-popup-footer button')
    await page.get('input[maxlength="300"]').setValue('Test party')
    expect(save().element.disabled).toBe(true)
    await page.get('input[type="datetime-local"]').setValue('2030-01-01T20:00')

    await save().trigger('click')
    await flushPromises()

    expect(showToast.mock.calls).toEqual([[i18n.global.t('common.apiError.saveFailed'), 'err']])
    expect(page.find('[role="dialog"]').exists()).toBe(true)
    page.unmount()
  })
})

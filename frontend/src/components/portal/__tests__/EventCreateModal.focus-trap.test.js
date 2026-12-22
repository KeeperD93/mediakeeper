/** The new movie night window: the keyboard stays in it, whatever leaves the page under it. */
import { beforeEach, describe, it, expect, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { nextTick } from 'vue'

const { apiGet, searchUsers, create } = vi.hoisted(() => ({
  apiGet: vi.fn(),
  searchUsers: vi.fn(),
  create: vi.fn(),
}))
vi.mock('@/composables/useApi', async importOriginal => ({
  ...(await importOriginal()),
  useApi: () => ({ apiGet }),
}))
vi.mock('@/composables/portal/useRooms', () => ({ useRooms: () => ({ create, searchUsers }) }))

import EventCreateModal from '@/components/portal/EventCreateModal.vue'
import i18n from '@/i18n'

const MOVIE = { tmdb_id: 12345, media_type: 'movie', title: 'Test Movie', year: '2024' }
const ALICE = { id: 2, display_name: 'Alice' }
const press = (key, options) =>
  document.activeElement.dispatchEvent(
    new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true, ...options }),
  )

async function openModal() {
  const modal = mount(EventCreateModal, {
    global: { plugins: [i18n] },
    attachTo: document.body,
  })
  await flushPromises()
  return modal
}
async function search(modal, field, text) {
  await modal.get(field).setValue(text)
  await vi.advanceTimersByTimeAsync(300)
  await nextTick()
}
const MEDIA = 'input[id$="-media"]'
const GUESTS = '.pt-evc-field:has(.pt-evc-search) ~ .pt-evc-field .pt-evc-search input'

beforeEach(() => {
  vi.useFakeTimers()
  apiGet.mockImplementation(url =>
    Promise.resolve(url.includes('/catalog/search') ? { items: [MOVIE] } : {}),
  )
  searchUsers.mockResolvedValue([ALICE])
})

describe('EventCreateModal, the window', () => {
  it('names itself, its fields and its choices', async () => {
    const modal = await openModal()
    const dialog = modal.get('[role="dialog"]')
    expect(document.getElementById(dialog.attributes('aria-labelledby')).tagName).toBe('H2')
    for (const field of modal.findAll('input, textarea')) {
      expect(field.element.labels, field.html()).toHaveLength(1)
    }
    const pressed = modal.findAll('[aria-pressed]').map(b => b.attributes('aria-pressed'))
    expect(pressed).toEqual(['true', 'false'])
    await modal.findAll('.pt-evc-toggle-btn')[1].trigger('click')
    expect(modal.findAll('.pt-evc-toggle-btn')[1].attributes('aria-pressed')).toBe('true')
    expect(modal.findAll('.pt-evc-capacity-chip[aria-pressed="true"]')).toHaveLength(1)
    modal.unmount()
  })

  it('takes the focus and loops Tab', async () => {
    const modal = await openModal()
    expect(document.activeElement).toBe(modal.get('[role="dialog"]').element)
    const close = modal.get('.pt-evc-x').element
    const cancel = modal.get('.pt-evc-btn--ghost').element // "Create" waits for the fields
    cancel.focus()
    press('Tab')
    expect(document.activeElement).toBe(close)
    modal.unmount()
  })

  it('closes the suggestions first on Escape, then itself', async () => {
    const modal = await openModal()
    await search(modal, MEDIA, 'Test')
    expect(modal.findAll('.pt-evc-result')).toHaveLength(1)

    press('Escape')
    await nextTick()
    expect(modal.findAll('.pt-evc-result')).toHaveLength(0)
    expect(modal.emitted('close')).toBeUndefined()

    press('Escape')
    expect(modal.emitted('close')).toHaveLength(1)
    modal.unmount()
  })

  it('keeps the keyboard after a pick and after a removal', async () => {
    const modal = await openModal()
    await search(modal, MEDIA, 'Test')
    modal.get('.pt-evc-result').element.focus()
    await modal.get('.pt-evc-result').trigger('click')
    expect(document.activeElement).toBe(modal.get(MEDIA).element)

    const remove = modal.get('.pt-evc-chip .pt-evc-chip-x')
    expect(remove.attributes('aria-label')).toContain('Test Movie')
    remove.element.focus()
    await remove.trigger('click')
    expect(document.activeElement).toBe(modal.get('[role="dialog"]').element)

    await search(modal, GUESTS, 'Ali')
    await modal.get('.pt-evc-result').trigger('click')
    expect(document.activeElement).toBe(modal.get(GUESTS).element)
    const removeGuest = modal.get('.pt-evc-user-chip .pt-evc-chip-x')
    expect(removeGuest.attributes('aria-label')).toContain('Alice')
    await removeGuest.trigger('click')
    expect(modal.find('.pt-evc-user-chip').exists()).toBe(false)
    expect(document.activeElement).toBe(modal.get('[role="dialog"]').element)
    modal.unmount()
  })
})

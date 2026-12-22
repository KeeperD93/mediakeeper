/**
 * What the XP bonus screen says when the server refuses or does not answer: nothing on
 * screen may read as done, and the bonus being typed stays there.
 */
import { afterEach, beforeEach, describe, it, expect, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const { api, showToast, confirm } = vi.hoisted(() => ({
  api: { apiGet: vi.fn(), apiPost: vi.fn(), apiPut: vi.fn(), apiDelete: vi.fn() },
  showToast: vi.fn(),
  confirm: vi.fn(),
}))
vi.mock('@/composables/useApi', async importOriginal => ({
  ...(await importOriginal()),
  useApi: () => api,
}))
vi.mock('@/composables/useToast', () => ({ useToast: () => ({ showToast }) }))
vi.mock('@/composables/useConfirm', () => ({ useConfirm: () => confirm }))

import { SESSION_ENDED } from '@/composables/apiClient'
import AdminXpEvents from '@/components/portal/admin/AdminXpEvents.vue'
import i18n from '@/i18n'

const EVENT = {
  id: 1,
  name: 'Christmas Boost',
  multiplier: 2,
  starts_at: '2026-12-01T00:00:00+00:00',
  ends_at: '2026-12-31T23:00:00+00:00',
  action_filter: 'event_created',
  title_criteria: null,
  enabled: true,
  is_active: true,
}

let screen
async function openScreen() {
  screen = mount(AdminXpEvents, {
    global: { plugins: [i18n], mocks: { $t: i18n.global.t } },
  })
  await flushPromises()
  showToast.mockClear()
}
const errors = () => showToast.mock.calls.filter(([, type]) => type === 'err').map(([text]) => text)

beforeEach(() => {
  vi.resetAllMocks()
  i18n.global.locale.value = 'en'
  vi.spyOn(console, 'error').mockImplementation(() => {})
  api.apiGet.mockImplementation(url =>
    Promise.resolve({ items: url.endsWith('/libraries') ? [] : [EVENT] }),
  )
  confirm.mockResolvedValue(true)
})
afterEach(() => screen.unmount())

describe('the XP bonus screen', () => {
  it('says of a bonus limited to an action that pays nothing that it does', async () => {
    await openScreen()
    expect(screen.get('.pt-xp-filter--unpaid').text()).toBe('Event created · pays nothing')
  })

  it.each([
    ['http_500', 'Save failed.'],
    ['ends_before_start', 'The end must come after the start.'],
  ])('keeps the form open and says why when a save fails (%s)', async (code, message) => {
    api.apiPut.mockRejectedValue(new Error(code))
    await openScreen()
    await screen.findAll('.pt-xp-row button')[0].trigger('click')
    await screen.get('.pt-popup-footer .pt-btn--primary').trigger('click')
    await flushPromises()

    expect(showToast.mock.calls).toEqual([[message, 'err']])
    expect(screen.find('[role="dialog"]').exists()).toBe(true)
  })

  it('says a bonus was not deleted, and keeps it listed', async () => {
    api.apiDelete.mockRejectedValue(new Error('http_500'))
    await openScreen()
    await screen.findAll('.pt-xp-row button')[1].trigger('click')
    await flushPromises()

    expect(showToast.mock.calls).toEqual([['Delete failed.', 'err']])
    expect(screen.findAll('.pt-xp-row')).toHaveLength(1)
  })

  it('keeps the list when it cannot be read again after a save', async () => {
    api.apiPut.mockResolvedValue({})
    await openScreen()
    await screen.findAll('.pt-xp-row button')[0].trigger('click')
    api.apiGet.mockRejectedValue(new Error('http_502'))
    await screen.get('.pt-popup-footer .pt-btn--primary').trigger('click')
    await flushPromises()

    expect(errors()).toEqual(['Load failed.'])
    expect(screen.findAll('.pt-xp-row')).toHaveLength(1)
  })

  it('does not claim there is no bonus when the list cannot be read', async () => {
    api.apiGet.mockRejectedValue(new Error('http_502'))
    await openScreen()
    expect(screen.get('.pt-empty').text()).toBe('Load failed.')
  })

  it('adds nothing when the session is over', async () => {
    api.apiDelete.mockRejectedValue(new Error(SESSION_ENDED))
    await openScreen()
    await screen.findAll('.pt-xp-row button')[1].trigger('click')
    await flushPromises()
    expect(errors()).toEqual([''])
  })
})

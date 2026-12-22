/** What the featured titles screen says when the server refuses or does not answer. */
import { beforeEach, describe, it, expect, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const { api, showToast } = vi.hoisted(() => ({
  api: { apiGet: vi.fn(), apiPost: vi.fn(), apiPut: vi.fn(), apiDelete: vi.fn() },
  showToast: vi.fn(),
}))
vi.mock('@/composables/useApi', async importOriginal => ({
  ...(await importOriginal()),
  useApi: () => api,
}))
vi.mock('@/composables/useToast', () => ({ useToast: () => ({ showToast }) }))

import AdminFeatured from '@/components/portal/admin/AdminFeatured.vue'
import i18n from '@/i18n'

const FEATURED = { id: 1, title: 'Test Movie', media_type: 'movie', sort_order: 0, active: true }
const FOUND = { id: 2, tmdb_id: 2, title: 'Test Movie 2', media_type: 'movie', year: '2024' }
const REFUSED = new Error('http_500')

async function openScreen() {
  const screen = mount(AdminFeatured, {
    global: { plugins: [i18n], mocks: { $t: i18n.global.t } },
  })
  await flushPromises()
  return screen
}

beforeEach(() => {
  vi.resetAllMocks()
  i18n.global.locale.value = 'en'
  vi.spyOn(console, 'error').mockImplementation(() => {})
  api.apiGet.mockImplementation(url =>
    Promise.resolve({ items: url.includes('/search') ? [FOUND] : [FEATURED] }),
  )
})

describe('the featured titles screen', () => {
  it('puts the switch back when a title could not be turned off', async () => {
    api.apiPut.mockRejectedValue(REFUSED)
    const screen = await openScreen()
    const box = screen.get('.pt-toggle-label input')
    await box.setValue(false)
    await flushPromises()

    expect(api.apiPut).toHaveBeenCalledWith('/api/portal/featured/1', { active: false })
    expect(showToast.mock.calls).toEqual([['Save failed.', 'err']])
    expect(box.element.checked).toBe(true)
    screen.unmount()
  })

  it('keeps the search when a title could not be added', async () => {
    api.apiPost.mockRejectedValue(REFUSED)
    const screen = await openScreen()
    await screen.get('.pt-input').setValue('Test')
    await screen.get('.pt-admin-toolbar button').trigger('click')
    await flushPromises()
    await screen.get('.pt-featured-result button').trigger('click')
    await flushPromises()

    expect(showToast.mock.calls).toEqual([['Save failed.', 'err']])
    expect(screen.get('.pt-input').element.value).toBe('Test')
    expect(screen.findAll('.pt-featured-result')).toHaveLength(1)
    screen.unmount()
  })

  it('keeps the title listed when it could not be removed', async () => {
    api.apiDelete.mockRejectedValue(REFUSED)
    const screen = await openScreen()
    const remove = screen.get('.pt-icon-btn')
    expect(remove.attributes('aria-label')).toBe('Delete Test Movie')
    await remove.trigger('click')
    await flushPromises()

    expect(showToast.mock.calls).toEqual([['Delete failed.', 'err']])
    expect(screen.findAll('.pt-admin-row')).toHaveLength(1)
    screen.unmount()
  })

  it('does not claim nothing is featured when the list cannot be read', async () => {
    api.apiGet.mockRejectedValue(REFUSED)
    const screen = await openScreen()
    expect(showToast.mock.calls).toEqual([['Load failed.', 'err']])
    expect(screen.get('.pt-empty').text()).toBe('Load failed.')
    screen.unmount()
  })
})

/**
 * The window that announces an update: once, whole, and it holds the keyboard. It used to cut
 * every list at five lines, what the administrator had to do included.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import WhatsNewModal from '@/components/WhatsNewModal.vue'

const { apiGet, apiPost, push } = vi.hoisted(() => ({
  apiGet: vi.fn(),
  apiPost: vi.fn(),
  push: vi.fn(),
}))
vi.mock('@/composables/useApi', () => ({ useApi: () => ({ apiGet, apiPost }) }))
vi.mock('vue-router', () => ({ useRouter: () => ({ push }) }))
vi.mock('vue-i18n', async importOriginal => ({
  ...(await importOriginal()),
  useI18n: () => ({ t: key => key, locale: { value: 'fr' } }),
}))

const SEEN = 'mk_changelog_combined_seen'
const todo = Array.from({ length: 7 }, (_, n) => `Aide — geste ${n + 1}`)
let check
beforeEach(() => {
  vi.clearAllMocks()
  localStorage.clear()
  check = { has_any_new: true, app_version: '1.2.3', portal_version: '1.2.4' }
  apiGet.mockImplementation(async path =>
    path.endsWith('/check')
      ? check
      : {
          versions: [
            { version: '1.2.3', date: '2026-01-01', admin: { Action: todo }, portal: null },
          ],
        },
  )
  apiPost.mockResolvedValue({ app_version: '1.2.3', portal_version: '1.2.4' })
})
async function open() {
  const wrapper = mount(WhatsNewModal, { attachTo: document.body })
  await flushPromises()
  return wrapper
}
const key = (name, options) =>
  document.dispatchEvent(new KeyboardEvent('keydown', { key: name, bubbles: true, ...options }))

describe('WhatsNewModal', () => {
  it('shows all there is to do, without cutting the list', async () => {
    const wrapper = await open()
    expect(wrapper.findAll('.clg-todo li').map(line => line.text())).toHaveLength(7)
    expect(wrapper.get('.clg-todo').text()).toContain('Geste 7')
    wrapper.unmount()
  })

  it('stays closed when nothing is new, when it was closed already, or when the server fails', async () => {
    check.has_any_new = false
    expect((await open()).find('[role=dialog]').exists()).toBe(false)

    check.has_any_new = true
    localStorage.setItem(SEEN, '1.2.3::1.2.4')
    expect((await open()).find('[role=dialog]').exists()).toBe(false)

    localStorage.clear()
    apiGet.mockRejectedValue(new Error('network'))
    expect((await open()).find('[role=dialog]').exists()).toBe(false)
  })

  it('takes the focus, answers Escape, and remembers it was read', async () => {
    const wrapper = await open()
    expect(document.activeElement).toBe(wrapper.get('.wn-panel').element)
    key('Escape')
    await flushPromises()
    expect(apiPost).toHaveBeenCalledWith('/api/changelog/combined/seen', {})
    expect(localStorage.getItem(SEEN)).toBe('1.2.3::1.2.4')
    expect(wrapper.find('[role=dialog]').exists()).toBe(false)
    wrapper.unmount()
  })

  it('leads to the page of every version', async () => {
    const wrapper = await open()
    await wrapper.get('.wn-earlier').trigger('click')
    expect(push).toHaveBeenCalledWith({ name: 'changelog' })
    expect(apiPost).toHaveBeenCalledTimes(1)
    wrapper.unmount()
  })
})

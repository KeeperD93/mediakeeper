/**
 * An entry of the navigation is marked while something waits behind it: seen, and read aloud.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount } from '@vue/test-utils'

const getFullRecalc = vi.fn()
vi.mock('vue-router', () => ({
  useRoute: () => ({ path: '/', query: {} }),
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
}))
vi.mock('@/composables/portal/usePortalAdminDebug', () => ({
  usePortalAdminDebug: () => ({ getFullRecalc }),
}))

import SidebarSubLink from '@/components/layout/SidebarSubLink.vue'
import { useRecalcAwaited } from '@/composables/portal/useRecalcAwaited'

const link = mark =>
  mount(SidebarSubLink, {
    props: { parentPath: '/admin/portal', tabId: 'debug', label: 'Debug', icon: 'i', mark },
  })

describe('SidebarSubLink', () => {
  it('has no mark when nothing waits', () => {
    const wrapper = link('')
    expect(wrapper.find('[role="img"]').exists()).toBe(false)
    expect(wrapper.attributes('title')).toBe('Debug')
  })

  it('says what waits', () => {
    const wrapper = link('something waits')
    expect(wrapper.find('[role="img"]').attributes('aria-label')).toBe('something waits')
    expect(wrapper.attributes('title')).toBe('Debug : something waits')
  })
})

describe('useRecalcAwaited', () => {
  beforeEach(() => vi.spyOn(console, 'error').mockImplementation(() => {}))

  it('keeps what it knew when the server does not answer', async () => {
    const { isAwaited, ask } = useRecalcAwaited()
    getFullRecalc.mockResolvedValue({ awaited_since: null, imported_since: '2026-03-10' })
    await ask()
    expect(isAwaited.value).toBe(true)
    getFullRecalc.mockRejectedValue(new Error('http_500'))
    await ask()
    expect(isAwaited.value).toBe(true)
    getFullRecalc.mockResolvedValue({ awaited_since: null, imported_since: null })
    await useRecalcAwaited().ask()
    expect(isAwaited.value).toBe(false)
  })
})

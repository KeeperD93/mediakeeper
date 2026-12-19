/**
 * The "MediaKeeper" wordmark, written as text in the admin sidebar and in the
 * setup wizard, takes the banner's two colours: "Media" inherits the text
 * colour, "Keeper" carries the brand violet.
 *
 * The split is in two sibling spans on purpose. Prettier runs with
 * htmlWhitespaceSensitivity "ignore" and may put them on separate lines; Vue
 * drops a whitespace node between two elements, but keeps one between text and
 * an element. These tests pin the rendered word so a reformat can never ship
 * "Media Keeper".
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'

const apiGet = vi.fn()
const apiPut = vi.fn()
const apiFetch = vi.fn()

vi.mock('vue-i18n', () => ({
  useI18n: () => ({ t: key => key }),
}))
vi.mock('@/composables/useApi', () => ({
  useApi: () => ({ apiGet, apiPut, apiFetch }),
  resolveApiError: (_message, fallback) => fallback,
}))
vi.mock('@/composables/useConfirm', () => ({ useConfirm: () => vi.fn() }))
vi.mock('@/composables/useToast', () => ({ useToast: () => ({ showToast: vi.fn() }) }))
vi.mock('@/i18n', () => ({
  getLocale: () => 'fr',
  setLocale: vi.fn(),
  AVAILABLE_LOCALES: [{ code: 'fr', label: 'Français', flag: 'FR' }],
}))
vi.mock('vue-router', () => ({
  useRoute: () => ({ path: '/dashboard', name: 'dashboard' }),
  useRouter: () => ({ push: vi.fn() }),
}))
vi.mock('@/composables/useSidebarCounters', () => ({
  useSidebarCounters: () => ({ counters: { value: {} } }),
}))
vi.mock('@/composables/useAppSidebar', () => ({
  useAppSidebar: () => ({
    appVersion: { value: '1.2.3' },
    hasNewChangelog: { value: false },
    provisionPortalEntry: vi.fn(),
  }),
}))
vi.mock('@/composables/useMobile', () => ({
  useMobile: () => ({ isMobile: { value: false } }),
}))

vi.mock('@/assets/styles/app-sidebar.css', () => ({}))
vi.mock('@/assets/styles/onboarding-wizard.css', () => ({}))

import AppSidebar from '@/components/layout/AppSidebar.vue'
import OnboardingWizard from '@/components/OnboardingWizard.vue'

const STUBS = {
  SidebarLink: true,
  SidebarSubLink: true,
  SidebarSection: true,
  SidebarUpdateNotice: true,
}

describe('MediaKeeper wordmark', () => {
  beforeEach(() => {
    apiGet.mockReset().mockImplementation(async url => {
      if (url === '/api/onboarding/status') {
        return { authenticated: true, onboarding_done: false }
      }
      if (url === '/api/system/timezone') {
        return { timezone: null, effective: 'UTC', groups: [{ offset: 0, zones: ['UTC'] }] }
      }
      if (url === '/api/settings/media-folders') return []
      return {}
    })
    apiFetch.mockReset().mockResolvedValue({})
    apiPut.mockReset().mockResolvedValue({})
  })

  describe('admin sidebar', () => {
    const openSidebar = (collapsed = false) =>
      mount(AppSidebar, { props: { collapsed }, global: { stubs: STUBS } })

    it('reads as one word, with no space in the middle', () => {
      const wrapper = openSidebar()
      expect(wrapper.get('.sb-logo-text').text()).toBe('MediaKeeper')
    })

    it('paints only the second half with the brand colour', () => {
      const wrapper = openSidebar()
      const halves = wrapper.get('.sb-logo-text').findAll('span')

      expect(halves.map(s => s.text())).toEqual(['Media', 'Keeper'])
      expect(halves[0].classes()).not.toContain('sb-logo-keeper')
      expect(halves[1].classes()).toContain('sb-logo-keeper')
    })

    it('hides the whole word when the sidebar is collapsed', () => {
      const wrapper = openSidebar(true)
      expect(wrapper.find('.sb-logo-text').exists()).toBe(false)
    })
  })

  describe('setup wizard', () => {
    it('reads as one word, with no space in the middle', async () => {
      const wrapper = mount(OnboardingWizard)
      await flushPromises()

      expect(wrapper.get('.ob-brand-name').text()).toBe('MediaKeeper')
    })

    it('paints only the second half with the brand colour', async () => {
      const wrapper = mount(OnboardingWizard)
      await flushPromises()
      const halves = wrapper.get('.ob-brand-name').findAll('span')

      expect(halves.map(s => s.text())).toEqual(['Media', 'Keeper'])
      expect(halves[1].classes()).toContain('ob-brand-keeper')
    })
  })
})

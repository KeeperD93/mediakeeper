// The bottom of the backoffice sidebar: the version, the links of the project, then About.
import { describe, it, expect, vi } from 'vitest'
import { mount } from '@vue/test-utils'

vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: key => key }) }))
vi.mock('@/composables/useApi', () => ({ useApi: () => ({ apiGet: vi.fn() }) }))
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
vi.mock('@/composables/useMobile', () => ({ useMobile: () => ({ isMobile: { value: false } }) }))

import AppSidebar from '@/components/layout/AppSidebar.vue'
import ProjectLinks from '@/components/common/ProjectLinks.vue'

const RouterLink = { props: ['to'], template: '<a :href="to"><slot /></a>' }

const mountSidebar = collapsed =>
  mount(AppSidebar, {
    props: { collapsed },
    global: {
      stubs: {
        'router-link': RouterLink,
        SidebarLink: true,
        SidebarSubLink: true,
        SidebarSection: true,
        SidebarUpdateNotice: true,
      },
    },
  })

const footerLinks = w =>
  w.findAll('.sb-footer a').map(link => link.attributes('aria-label') ?? link.attributes('href'))

describe('the bottom of the sidebar', () => {
  it('shows the links of the project between the version and About', () => {
    const w = mountSidebar(false)
    expect(footerLinks(w)).toEqual(['/changelog', 'Discord', 'GitHub', 'Wiki', '/about'])
    expect(w.findComponent(ProjectLinks).props('stacked')).toBe(false)
  })

  it('keeps them once collapsed, one above the other', () => {
    const w = mountSidebar(true)
    expect(footerLinks(w)).toEqual(['/changelog', 'Discord', 'GitHub', 'Wiki'])
    expect(w.findComponent(ProjectLinks).props('stacked')).toBe(true)
  })
})

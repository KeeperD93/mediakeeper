/**
 * The portal navigation bar writes "MediaKeeper" in the banner's two colours,
 * like the admin sidebar does.
 *
 * The name is not translated, so the halves are written in the template; the
 * `portal.nav.brand` key stays for the logo's alt text. Two sibling spans, so a
 * reformat cannot turn the word into "Media Keeper".
 */
import { describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import { ref } from 'vue'

import PortalNav from '@/components/portal/PortalNav.vue'

vi.mock('vue-router', () => ({
  useRouter: () => ({
    push: vi.fn(),
    replace: vi.fn(),
    currentRoute: ref({ fullPath: '/portal' }),
  }),
}))
vi.mock('vue-i18n', async importOriginal => ({
  ...(await importOriginal()),
  useI18n: () => ({ t: key => key }),
}))
vi.mock('@/composables/useSignOut', () => ({ useSignOut: () => ({ signOut: vi.fn() }) }))
vi.mock('@/composables/portal/useSearchHotkey', () => ({ useSearchHotkey: vi.fn() }))
vi.mock('@/composables/portal/usePortalAuth', () => ({ usePortalAuth: () => ({ ui: ref({}) }) }))
vi.mock('@/composables/portal/useAppInstall', () => ({
  useAppInstall: () => ({ way: ref(null), steps: ref([]), install: vi.fn() }),
}))

function openNav() {
  return mount(PortalNav, {
    props: { profile: { display_name: 'Alice' } },
    global: {
      stubs: {
        NotificationBell: true,
        CalendarButton: true,
        PortalSearchBox: true,
        MkAvatar: true,
        DonationOverlay: true,
        FeedbackModal: true,
        PortalInstallSteps: true,
      },
    },
  })
}

describe('PortalNav — the wordmark', () => {
  it('reads as one word, with no space in the middle', () => {
    expect(openNav().get('.pt-brand-text').text()).toBe('MediaKeeper')
  })

  it('paints only the second half with the brand colour', () => {
    const halves = openNav().get('.pt-brand-text').findAll('span')

    expect(halves.map(s => s.text())).toEqual(['Media', 'Keeper'])
    expect(halves[0].classes()).not.toContain('pt-brand-keeper')
    expect(halves[1].classes()).toContain('pt-brand-keeper')
  })

  it('keeps the translated name on the logo, for screen readers', () => {
    expect(openNav().get('.pt-brand-img').attributes('alt')).toBe('portal.nav.brand')
  })
})

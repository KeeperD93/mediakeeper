/** The lines of the avatar menu that lead to a page of their own. */
import { describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import { defineComponent, h, ref } from 'vue'

import { usePortalNav } from '@/components/portal/usePortalNav'

const push = vi.fn()

vi.mock('vue-router', () => ({
  useRouter: () => ({ push, replace: vi.fn(), currentRoute: ref({ fullPath: '/portal' }) }),
}))
vi.mock('vue-i18n', async importOriginal => ({
  ...(await importOriginal()),
  useI18n: () => ({ t: key => key }),
}))
vi.mock('@/composables/useSignOut', () => ({ useSignOut: () => ({ signOut: vi.fn() }) }))
vi.mock('@/composables/portal/useSearchHotkey', () => ({ useSearchHotkey: vi.fn() }))

function setup() {
  let nav
  const emit = vi.fn()
  mount(
    defineComponent({
      setup() {
        nav = usePortalNav({ activeTab: 'portal-home', showRequestsTab: false }, emit)
        return () => h('div')
      },
    }),
  )
  return { nav, emit }
}

describe('usePortalNav, the avatar menu', () => {
  it.each([
    ['goToChangelog', 'portal-changelog'],
    ['goToYearInReview', 'portal-wrapped'],
  ])('closes and opens its page: %s', (entry, name) => {
    const { nav, emit } = setup()
    nav.toggleMenu()

    nav[entry]()

    expect(push).toHaveBeenLastCalledWith({ name })
    expect(nav.menuOpen.value).toBe(false)
    expect(emit).not.toHaveBeenCalled()
  })
})

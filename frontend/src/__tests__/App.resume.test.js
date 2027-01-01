/**
 * Whoever signs in, to the portal or to the backoffice, gets their notifications back on a
 * device they had signed out of; a failure there costs them nothing else.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { shallowMount, flushPromises } from '@vue/test-utils'
import { ref } from 'vue'

const mocks = vi.hoisted(() => ({ resume: vi.fn(), logout: vi.fn() }))
const isAuthenticated = ref(false)
const isPortalAuth = ref(false)
const sessionRenewals = ref(0)

vi.mock('vue-router', () => ({
  useRoute: () => ({ fullPath: '/', meta: {}, name: 'login', query: {} }),
  useRouter: () => ({ currentRoute: ref({ name: 'login' }) }),
}))
vi.mock('@/composables/useAuth', () => ({
  useAuth: () => ({ isAuthenticated, sessionRenewals, logout: mocks.logout }),
}))
vi.mock('@/composables/portal/usePortalAuth', () => ({ usePortalAuth: () => ({ isPortalAuth }) }))
vi.mock('@/composables/portal/usePushDevice', () => ({
  usePushDevice: () => ({ resume: mocks.resume }),
}))

import i18n from '@/i18n'
import App from '@/App.vue'

let app

describe('App, somebody signs in', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mocks.resume.mockResolvedValue()
    isAuthenticated.value = false
    isPortalAuth.value = false
    app = shallowMount(App, { global: { plugins: [i18n], stubs: { 'router-view': true } } })
  })
  afterEach(() => app.unmount())

  it.each([
    ['a member', isPortalAuth],
    ['an administrator', isAuthenticated],
  ])('resumes the notifications of %s, once', async (_who, signedIn) => {
    expect(mocks.resume).not.toHaveBeenCalled()

    signedIn.value = true
    await flushPromises()
    // The administrator's portal session opens later: they did not sign in twice.
    isPortalAuth.value = true
    await flushPromises()

    expect(mocks.resume).toHaveBeenCalledTimes(1)
  })

  it('resumes them again for whoever changes their password here', async () => {
    isAuthenticated.value = true
    await flushPromises()

    // Every session of the account is closed by it, and its devices are silent, this one included.
    sessionRenewals.value++
    await flushPromises()

    expect(mocks.resume).toHaveBeenCalledTimes(2)
  })

  it('goes on when that fails', async () => {
    const logged = vi.spyOn(console, 'error').mockImplementation(() => {})
    mocks.resume.mockRejectedValue(new Error('http_502'))

    isPortalAuth.value = true
    await flushPromises()

    expect(logged).toHaveBeenCalledWith('[App.resume]', expect.any(Error))
  })
})

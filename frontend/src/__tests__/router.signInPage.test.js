/**
 * Router guard, way out: whatever sends an open page to the sign-in (a sign-out, a
 * session that ended, a restarted server) loads it in full, and nothing else moves
 * the page meanwhile. A first visit keeps the lighter in-app navigation.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises } from '@vue/test-utils'

const page = vi.hoisted(() => ({ target: '', opened: [] }))
const serverAnswers = vi.hoisted(() => vi.fn())
const auth = vi.hoisted(() => ({
  checkAuth: vi.fn(async () => false),
  isAuthenticated: { value: false },
  mustChangePassword: { value: false },
}))
const portal = vi.hoisted(() => ({
  checkPortalAuth: vi.fn(async () => false),
  isPortalAuth: { value: false },
  profile: { value: null },
}))

vi.mock('@/utils/signInPage', () => ({
  isLeavingForSignIn: () => page.target !== '',
  chooseSignInPage: href => {
    page.target = href
  },
  stayOnPage: () => {
    page.target = ''
  },
  openSignInPage: (href = page.target) => {
    page.target = href
    page.opened.push(href)
  },
}))
vi.mock('@/composables/serverAnswers', () => ({ serverAnswers }))
vi.mock('@/composables/useAuth', () => ({ useAuth: () => auth }))
vi.mock('@/composables/useApi', () => ({ fetchApiResponse: vi.fn() }))
vi.mock('@/composables/portal/usePortalAuth', () => ({ usePortalAuth: () => portal }))
vi.mock('@/composables/portal/useMaintenance', () => ({
  useMaintenance: () => ({ fetchMaintenanceState: async () => ({ enabled: false }) }),
}))
vi.mock('@/components/layout/AppLayout.vue', () => ({ default: { template: '<div />' } }))
vi.mock('@/views/DashboardView.vue', () => ({ default: { template: '<div />' } }))
vi.mock('@/components/portal/PortalLayout.vue', () => ({ default: { template: '<div />' } }))
vi.mock('@/views/portal/PortalHome.vue', () => ({ default: { template: '<div />' } }))
vi.mock('@/views/LoginView.vue', () => ({ default: { template: '<div />' } }))

const LOGGED_OUT = { name: 'login', query: { logged_out: '1' } }
let router

async function openApp(path, { admin = false, member = false }) {
  auth.isAuthenticated.value = admin
  portal.isPortalAuth.value = member
  await router.push(path)
  expect(page.opened).toEqual([])
}

const shown = () => router.currentRoute.value.fullPath

beforeEach(async () => {
  vi.resetModules() // A fresh page each time: the router keeps where it is.
  page.target = ''
  page.opened = []
  serverAnswers.mockReset().mockResolvedValue(true)
  auth.isAuthenticated.value = false
  portal.isPortalAuth.value = false
  window.scrollTo = vi.fn() // jsdom cannot scroll
  router = (await import('@/router')).default
})

describe('router guard — leaving for the sign-in page', () => {
  it.each([
    ['the admin side', '/', { admin: true }],
    ['the portal', '/portal', { member: true }],
  ])('loads it in full after a sign-out from %s', async (_, path, session) => {
    await openApp(path, session)

    router.push(LOGGED_OUT)
    await flushPromises()

    expect(page.opened).toEqual(['/login?logged_out=1'])
    expect(shown()).toBe(path)
  })

  it('loads it in full when a page asks for a session that is over', async () => {
    await openApp('/portal', { member: true })
    portal.isPortalAuth.value = false

    router.push('/')
    await flushPromises()

    expect(page.opened).toEqual(['/login?redirect=/'])
  })

  it('leaves the hash out, which could turn the load into a mere scroll', async () => {
    await openApp('/', { admin: true })

    router.push('/login#main-content')
    await flushPromises()

    expect(page.opened).toEqual(['/login'])
  })

  it('keeps the signed-out address when another navigation ends there meanwhile', async () => {
    await openApp('/portal', { member: true })
    router.push(LOGGED_OUT)
    await flushPromises()
    portal.isPortalAuth.value = false

    router.push('/')
    await flushPromises()

    expect(new Set(page.opened)).toEqual(new Set(['/login?logged_out=1']))
    expect(shown()).toBe('/portal')
  })

  it('lets a sign-out replace the address an expired call had chosen', async () => {
    await openApp('/portal', { member: true })
    page.target = '/login?redirect=%2Fportal'

    router.push(LOGGED_OUT)
    await flushPromises()

    expect(page.opened).toEqual(['/login?logged_out=1'])
  })

  it('opens it inside the app while the server is down, to wait there', async () => {
    await openApp('/portal', { member: true })
    serverAnswers.mockResolvedValue(false)

    await router.push(LOGGED_OUT)
    expect(shown()).toBe('/login?logged_out=1')
    expect(page).toMatchObject({ target: '/login?logged_out=1', opened: [] })

    // Nothing else opens meanwhile; back up, the first move loads the page in full.
    await router.push('/portal')
    expect(shown()).toBe('/login?logged_out=1')
    serverAnswers.mockResolvedValue(true)
    router.push('/portal')
    await flushPromises()
    expect(page.opened).toEqual(['/login?logged_out=1'])
  })

  it('stays usable when the server is down and that page was never loaded', async () => {
    vi.spyOn(console, 'warn').mockImplementation(() => {})
    await openApp('/portal', { member: true })
    serverAnswers.mockResolvedValue(false)
    router.beforeResolve(() => {
      throw new Error('Failed to fetch dynamically imported module')
    })

    await expect(router.push(LOGGED_OUT)).rejects.toThrow('Failed to fetch')

    expect(shown()).toBe('/portal')
    expect(page.target).toBe('')
  })

  it('opens it inside the app on a first visit, and stays there when sent back', async () => {
    await router.push('/portal')
    expect(shown()).toBe('/login?redirect=/portal')

    await router.push('/')
    expect(shown()).toBe('/login?redirect=/')
    expect(page.opened).toEqual([])
  })
})

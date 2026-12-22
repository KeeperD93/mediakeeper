/**
 * Both account menus: the page is left only for a sign-out the server has confirmed, and
 * this device gets no notification after it.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { TOAST_TYPE } from '@/constants/toast'

const push = vi.hoisted(() => vi.fn())
const logout = vi.hoisted(() => vi.fn())
const showToast = vi.hoisted(() => vi.fn())
const device = vi.hoisted(() => ({ pause: vi.fn(), letGo: vi.fn(), resume: vi.fn() }))

vi.mock('vue-router', () => ({ useRouter: () => ({ push }) }))
vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: key => key }) }))
vi.mock('@/composables/useAuth', () => ({ useAuth: () => ({ logout }) }))
vi.mock('@/composables/useToast', () => ({ useToast: () => ({ showToast }) }))
vi.mock('@/composables/portal/usePushDevice', () => ({ usePushDevice: () => device }))

import { useSignOut } from '@/composables/useSignOut'

describe('useSignOut', () => {
  let steps

  beforeEach(() => {
    vi.clearAllMocks()
    steps = []
    const step = name => async () => void steps.push(name)
    device.pause.mockImplementation(step('pause'))
    device.letGo.mockImplementation(step('letGo'))
    device.resume.mockImplementation(step('resume'))
    push.mockImplementation(step('leave'))
    logout.mockImplementation(async () => {
      steps.push('logout')
      return true
    })
  })
  afterEach(() => vi.useRealTimers())

  it('leaves for the sign-in page once confirmed, the notifications stopped', async () => {
    await useSignOut().signOut()

    // While the session is open for the portal, and once it is over for the browser.
    expect(steps).toEqual(['pause', 'logout', 'letGo', 'leave'])
    expect(push).toHaveBeenCalledExactlyOnceWith({ name: 'login', query: { logged_out: '1' } })
    expect(showToast).not.toHaveBeenCalled()
  })

  it('says so and stays otherwise, the notifications back on, ready for another try', async () => {
    logout.mockResolvedValueOnce(false).mockResolvedValueOnce(true)
    const { signOut } = useSignOut()

    await signOut()
    expect(showToast).toHaveBeenCalledExactlyOnceWith('login.logoutFailed', TOAST_TYPE.ERR)
    expect(steps).toEqual(['pause', 'resume'])

    await signOut()
    expect(push).toHaveBeenCalledOnce()
  })

  it.each([
    ['fails', () => Promise.reject(new Error('http_502'))],
    ['never answers', () => new Promise(() => {})],
  ])('signs out all the same when what stops them %s', async (_label, stuck) => {
    vi.useFakeTimers()
    vi.spyOn(console, 'error').mockImplementation(() => {})
    device.pause.mockImplementation(stuck)
    device.letGo.mockImplementation(stuck)

    const done = useSignOut().signOut()
    await vi.advanceTimersByTimeAsync(10_000)
    await done

    expect(steps).toEqual(['logout', 'leave'])
  })
})

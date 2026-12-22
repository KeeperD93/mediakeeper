/**
 * Both account menus: the page is left only for a sign-out the server has confirmed, and
 * this device gets no notification after it.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { TOAST_TYPE } from '@/constants/toast'

const ADDRESS = 'https://push.example.net/push/abc'
const push = vi.hoisted(() => vi.fn())
const logout = vi.hoisted(() => vi.fn())
const showToast = vi.hoisted(() => vi.fn())
const device = vi.hoisted(() => ({ address: vi.fn(), letGo: vi.fn() }))

vi.mock('vue-router', () => ({ useRouter: () => ({ push }) }))
vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: key => key }) }))
vi.mock('@/composables/useAuth', () => ({ useAuth: () => ({ logout }) }))
vi.mock('@/composables/useToast', () => ({ useToast: () => ({ showToast }) }))
vi.mock('@/composables/portal/usePushDevice', () => ({ usePushDevice: () => device }))

import { useSignOut } from '@/composables/useSignOut'

describe('useSignOut', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    device.address.mockResolvedValue(ADDRESS)
    device.letGo.mockResolvedValue()
    logout.mockResolvedValue({ success: true, mark: 'mark-of-alice' })
  })
  afterEach(() => vi.useRealTimers())

  it('leaves for the sign-in page once confirmed, the notifications stopped', async () => {
    await useSignOut().signOut()

    expect(logout).toHaveBeenCalledExactlyOnceWith(ADDRESS)
    expect(device.letGo).toHaveBeenCalledExactlyOnceWith('mark-of-alice')
    expect(push).toHaveBeenCalledExactlyOnceWith({ name: 'login', query: { logged_out: '1' } })
    // Leaving loads the page in full, which would cut the browser short.
    expect(device.letGo).toHaveBeenCalledBefore(push)
    expect(showToast).not.toHaveBeenCalled()
  })

  it('says so and changes nothing otherwise, ready for another try', async () => {
    logout.mockResolvedValueOnce(null)
    const { signOut } = useSignOut()

    await signOut()
    expect(showToast).toHaveBeenCalledExactlyOnceWith('login.logoutFailed', TOAST_TYPE.ERR)
    expect(device.letGo).not.toHaveBeenCalled()
    expect(push).not.toHaveBeenCalled()

    await signOut()
    expect(push).toHaveBeenCalledOnce()
  })

  it.each([
    ['fails', () => Promise.reject(new Error('no push service'))],
    ['never answers', () => new Promise(() => {})],
  ])('signs out all the same when the browser %s', async (_label, stuck) => {
    vi.useFakeTimers()
    vi.spyOn(console, 'error').mockImplementation(() => {})
    device.address.mockImplementation(stuck)
    device.letGo.mockImplementation(stuck)

    const done = useSignOut().signOut()
    await vi.advanceTimersByTimeAsync(10_000)
    await done

    expect(logout).toHaveBeenCalledOnce()
    expect(push).toHaveBeenCalledOnce()
  })
})

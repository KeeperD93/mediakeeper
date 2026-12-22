/** Both account menus: the page is left only for a sign-out the server has confirmed. */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { TOAST_TYPE } from '@/constants/toast'

const push = vi.hoisted(() => vi.fn())
const logout = vi.hoisted(() => vi.fn())
const showToast = vi.hoisted(() => vi.fn())

vi.mock('vue-router', () => ({ useRouter: () => ({ push }) }))
vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: key => key }) }))
vi.mock('@/composables/useAuth', () => ({ useAuth: () => ({ logout }) }))
vi.mock('@/composables/useToast', () => ({ useToast: () => ({ showToast }) }))

import { useSignOut } from '@/composables/useSignOut'

describe('useSignOut', () => {
  beforeEach(() => vi.clearAllMocks())

  it('leaves for the sign-in page once confirmed', async () => {
    logout.mockResolvedValue(true)

    await useSignOut().signOut()

    expect(push).toHaveBeenCalledExactlyOnceWith({ name: 'login', query: { logged_out: '1' } })
    expect(showToast).not.toHaveBeenCalled()
  })

  it('says so and stays otherwise, ready for another try', async () => {
    logout.mockResolvedValueOnce(false).mockResolvedValueOnce(true)
    const { signOut } = useSignOut()

    await signOut()
    expect(showToast).toHaveBeenCalledExactlyOnceWith('login.logoutFailed', TOAST_TYPE.ERR)
    expect(push).not.toHaveBeenCalled()

    await signOut()
    expect(push).toHaveBeenCalledOnce()
  })
})

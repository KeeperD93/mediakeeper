/**
 * Sign-in page, existing admin session: a temporary password is changed on the
 * dashboard first. Sent back to a page that needs the portal, the admin would be
 * refused there and return to the sign-in page, in an endless reload.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'

const ENTER_URL = '/api/portal/admin/requests/enter'
const REDIRECT = '/admin/portal/stats'
const replace = vi.hoisted(() => vi.fn())
const route = vi.hoisted(() => ({ query: {} }))
const mustChangePassword = vi.hoisted(() => ({ value: false }))
const fetchApiResponse = vi.hoisted(() => vi.fn())
const checkAuth = vi.hoisted(() => vi.fn())
const checkPortalAuth = vi.hoisted(() => vi.fn())
const signInPage = vi.hoisted(() => ({
  isLeavingForSignIn: vi.fn(() => false),
  openSignInPage: vi.fn(),
}))

vi.mock('vue-router', () => ({
  useRoute: () => route,
  useRouter: () => ({ replace }),
}))
vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: key => key }) }))
vi.mock('@/composables/useAuth', () => ({
  useAuth: () => ({ checkAuth, mustChangePassword }),
}))
vi.mock('@/composables/portal/usePortalAuth', () => ({
  usePortalAuth: () => ({ checkPortalAuth }),
}))
vi.mock('@/composables/useApi', () => ({ fetchApiResponse }))
vi.mock('@/utils/signInPage', () => signInPage)

import { ref } from 'vue'
import { useLoginRedirect } from '@/composables/useLoginRedirect'
import { STORAGE_KEYS } from '@/constants/storage'

async function startSignInPage() {
  const flow = useLoginRedirect({
    username: ref(''),
    errorMsg: ref(''),
    loggedOutMsg: ref(''),
  })
  await flow.start()
}

function enterCalls() {
  return fetchApiResponse.mock.calls.filter(([url]) => url === ENTER_URL)
}

beforeEach(() => {
  replace.mockReset()
  route.query = { redirect: REDIRECT }
  mustChangePassword.value = false
  checkAuth.mockReset().mockResolvedValue(true)
  checkPortalAuth.mockReset()
  fetchApiResponse.mockReset().mockResolvedValue({ status: 200, ok: true })
})

describe('useLoginRedirect — existing admin session', () => {
  it('sends an admin with a temporary password to the dashboard', async () => {
    mustChangePassword.value = true

    await startSignInPage()

    expect(replace).toHaveBeenCalledExactlyOnceWith('/')
    expect(enterCalls()).toHaveLength(0)
  })

  it('honours the requested page once the password is changed', async () => {
    await startSignInPage()

    expect(enterCalls()).toHaveLength(1)
    expect(replace).toHaveBeenCalledExactlyOnceWith(REDIRECT)
  })

  it('sends an admin the portal is closed to where they can work', async () => {
    fetchApiResponse.mockImplementation(async url =>
      url === ENTER_URL ? { status: 401, ok: false } : { status: 200, ok: true },
    )

    await startSignInPage()

    expect(replace).toHaveBeenCalledExactlyOnceWith('/')
  })
})

describe('useLoginRedirect — a page left for the sign-in after a refusal', () => {
  beforeEach(() => {
    sessionStorage.setItem(STORAGE_KEYS.SESSION_EXPIRED, '1')
    checkPortalAuth.mockResolvedValue(false)
  })

  async function whatItSays(meanwhile = () => {}) {
    const [errorMsg, submitting] = [ref(''), ref(false)]
    const flow = useLoginRedirect({
      username: ref(''),
      loggedOutMsg: ref(''),
      errorMsg,
      submitting,
    })
    const started = flow.start()
    await vi.waitFor(() => expect(checkAuth).toHaveBeenCalled())
    meanwhile(errorMsg, submitting)
    await started
    expect(sessionStorage.getItem(STORAGE_KEYS.SESSION_EXPIRED)).toBeNull()
    return errorMsg.value
  }

  it('says the session expired when none is open', async () => {
    checkAuth.mockResolvedValue(false)
    expect(await whatItSays()).toBe('login.sessionExpired')
  })

  it('does not say it to an admin whose session is good, the portal alone being closed', async () => {
    fetchApiResponse.mockImplementation(async url =>
      url === ENTER_URL ? { status: 401, ok: false } : { status: 200, ok: true },
    )
    expect(await whatItSays()).toBe('')
    expect(replace).toHaveBeenCalledExactlyOnceWith('/')
  })

  it.each([
    ['refused', 'invalid_credentials', false],
    ['under way', '', true],
  ])('leaves the last word to a sign-in %s meanwhile', async (_, said, busy) => {
    checkAuth.mockResolvedValue(false)
    const signIn = (errorMsg, submitting) => {
      errorMsg.value = said
      submitting.value = busy
    }
    expect(await whatItSays(signIn)).toBe(said)
  })
})

describe('useLoginRedirect — opened inside the app while the server is down', () => {
  it('waits for the server, then loads the page in full, once', async () => {
    vi.useFakeTimers()
    signInPage.isLeavingForSignIn.mockReturnValue(true)
    fetchApiResponse
      .mockRejectedValueOnce(new TypeError('Failed to fetch'))
      .mockResolvedValueOnce({ status: 502, ok: false })
    const flow = useLoginRedirect({ loggedOutMsg: ref('') })

    const started = flow.start()
    await vi.advanceTimersByTimeAsync(1500)
    expect(signInPage.openSignInPage).not.toHaveBeenCalled()
    await vi.advanceTimersByTimeAsync(1500)
    await started

    expect(signInPage.openSignInPage).toHaveBeenCalledExactlyOnceWith()
    // The fresh page does the rest: this one shows no form and asks nothing more.
    expect(flow.backendReady.value).toBe(false)
    expect(checkAuth).not.toHaveBeenCalled()
    signInPage.isLeavingForSignIn.mockReturnValue(false)
    vi.useRealTimers()
  })
})

describe('useLoginRedirect — the server cannot say whether a session is open', () => {
  const RETRY_MS = 15_000

  beforeEach(() => {
    vi.useFakeTimers()
    checkAuth.mockResolvedValueOnce(null)
    checkPortalAuth.mockResolvedValue(false)
  })
  afterEach(() => vi.useRealTimers())

  const openPage = async submitting => {
    const flow = useLoginRedirect({
      username: ref(''),
      errorMsg: ref(''),
      loggedOutMsg: ref(''),
      submitting,
    })
    await flow.start()
    return flow
  }

  it('shows the form, asks again later and goes on without a password', async () => {
    const flow = await openPage(ref(false))
    expect(flow.backendReady.value).toBe(true)
    expect(replace).not.toHaveBeenCalled()

    await vi.advanceTimersByTimeAsync(RETRY_MS)
    expect(replace).toHaveBeenCalledExactlyOnceWith(REDIRECT)
    await vi.advanceTimersByTimeAsync(10 * RETRY_MS)
    expect(checkAuth).toHaveBeenCalledTimes(2)
  })

  it('asks again too when the portal cannot be reopened for the admin just now', async () => {
    checkAuth.mockReset().mockResolvedValue(true)
    fetchApiResponse.mockImplementation(async url =>
      url === ENTER_URL && enterCalls().length === 1 ? { status: 429 } : { status: 200, ok: true },
    )
    await openPage(ref(false))
    expect(replace).not.toHaveBeenCalled()

    await vi.advanceTimersByTimeAsync(RETRY_MS)
    expect(replace).toHaveBeenCalledExactlyOnceWith(REDIRECT)
  })

  it('leaves a sign-in under way alone', async () => {
    const submitting = ref(true)
    await openPage(submitting)

    await vi.advanceTimersByTimeAsync(RETRY_MS)
    expect(checkAuth).toHaveBeenCalledTimes(1)
    submitting.value = false
    await vi.advanceTimersByTimeAsync(RETRY_MS)
    expect(replace).toHaveBeenCalledOnce()
  })

  it('stops asking on a refusal, or once the page is left', async () => {
    checkAuth.mockReset().mockResolvedValueOnce(null).mockResolvedValueOnce(false)
    await openPage(ref(false))
    await vi.advanceTimersByTimeAsync(10 * RETRY_MS)
    expect(checkAuth).toHaveBeenCalledTimes(2)

    checkAuth.mockReset().mockResolvedValue(null)
    const flow = await openPage(ref(false))
    flow.dispose()
    await vi.advanceTimersByTimeAsync(10 * RETRY_MS)
    expect(checkAuth).toHaveBeenCalledTimes(1)
    expect(replace).not.toHaveBeenCalled()
  })
})

describe('useLoginRedirect — the page asked for, while the session check runs', () => {
  it.each([
    ['an admin', REDIRECT, checkAuth],
    ['a member', '/portal/requests/42', checkPortalAuth],
  ])('sends %s there though the address moves on meanwhile', async (_, asked, check) => {
    route.query = { redirect: asked }
    checkAuth.mockResolvedValue(false)
    let answer
    check.mockReturnValue(
      new Promise(resolve => {
        answer = resolve
      }),
    )
    const started = startSignInPage()
    await vi.waitFor(() => expect(check).toHaveBeenCalled())

    // A sign-in sent meanwhile has reached that page: its address has no redirect.
    route.query = {}
    answer(true)
    await started

    expect(replace).toHaveBeenLastCalledWith(asked)
  })
})

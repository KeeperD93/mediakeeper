/**
 * Sign-in and password change failures: a rate limit follows the shared rule
 * (the server's reason, else its toast), a server failure is never read as
 * "invalid credentials", and a proxy error page reads as its status. A
 * password change answered by a page that is not JSON is never a success.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'

vi.mock('@/composables/handle429', async importOriginal => ({
  parseRetryAfter: (await importOriginal()).parseRetryAfter,
  rateLimitCode: vi.fn(),
}))
vi.mock('@/composables/useApi', () => ({
  fetchApiResponse: vi.fn(),
  useApi: () => ({ apiPut: vi.fn(), loading: { value: false }, error: { value: null } }),
}))

import { rateLimitCode } from '@/composables/handle429'
import { fetchApiResponse } from '@/composables/useApi'
import { usePortalAuth } from '@/composables/portal/usePortalAuth'
import { useAuth } from '@/composables/useAuth'

const answer = (status, body, headers = {}) => ({
  ok: false,
  status,
  headers: new Headers(headers),
  text: async () => JSON.stringify(body),
  json: async () => body,
})

describe('useAuth — failures', () => {
  beforeEach(() => vi.clearAllMocks())

  it('a rate-limited login throws the code the shared rule gives', async () => {
    const res = answer(429, { detail: 'login_blocked' })
    fetchApiResponse.mockResolvedValue(res)
    rateLimitCode.mockReturnValue('login_blocked')

    await expect(useAuth().login('someone', 'not-a-real-password')).rejects.toThrow('login_blocked')
    expect(rateLimitCode).toHaveBeenCalledWith(res, { detail: 'login_blocked' })
  })

  it('tells the server whether to stay signed in', async () => {
    fetchApiResponse.mockResolvedValue(answer(401, { detail: 'invalid_credentials' }))

    await useAuth()
      .login('someone', 'not-a-real-password', true)
      .catch(() => {})

    const [url, { body }] = fetchApiResponse.mock.calls[0]
    expect(url).toBe('/api/auth/portal-login')
    expect(JSON.parse(body)).toEqual({
      username: 'someone',
      password: 'not-a-real-password',
      remember: true,
    })
  })

  it('a refused sign-in carries the wait the server gave', async () => {
    fetchApiResponse.mockResolvedValue(
      answer(429, { detail: 'login_rate_limited' }, { 'Retry-After': '42' }),
    )
    rateLimitCode.mockReturnValue('login_rate_limited')

    await expect(useAuth().login('someone', 'not-a-real-password')).rejects.toMatchObject({
      message: 'login_rate_limited',
      retryAfter: 42,
    })
  })

  it('a refused sign-in without a wait carries none', async () => {
    fetchApiResponse.mockResolvedValue(answer(429, { detail: 'login_blocked' }))
    rateLimitCode.mockReturnValue('login_blocked')

    await expect(useAuth().login('someone', 'not-a-real-password')).rejects.toMatchObject({
      message: 'login_blocked',
      retryAfter: null,
    })
  })

  it('a server failure at sign-in is not read as wrong credentials', async () => {
    fetchApiResponse.mockResolvedValue(answer(500, { error: 'internal_error' }))

    await expect(useAuth().login('someone', 'not-a-real-password')).rejects.toThrow('http_500')
  })

  it('a refused sign-in without a reason still reads as wrong credentials', async () => {
    fetchApiResponse.mockResolvedValue(answer(401, {}))

    await expect(useAuth().login('someone', 'not-a-real-password')).rejects.toThrow(
      'invalid_credentials',
    )
  })

  it('a member the server accepted is signed in although the app files are gone', async () => {
    vi.doMock('@/composables/portal/usePortalAuth', () => {
      throw new Error('Failed to fetch dynamically imported module')
    })
    const accepted = { scope: 'portal', profile: { id: 7, display_name: 'Bob' } }
    fetchApiResponse.mockResolvedValue({ ...answer(200, accepted), ok: true })

    await expect(useAuth().login('bob', 'not-a-real-password')).resolves.toEqual(accepted)
    expect(usePortalAuth().profile.value).toEqual(accepted.profile)
  })

  it('a rate-limited password change throws the code the shared rule gives', async () => {
    const res = answer(429, { error: 'Rate limit exceeded' })
    fetchApiResponse.mockResolvedValue(res)
    rateLimitCode.mockReturnValue('rate_limited_notified')

    await expect(useAuth().changePassword('old-one', 'new-one')).rejects.toThrow(
      'rate_limited_notified',
    )
    expect(rateLimitCode).toHaveBeenCalledWith(res, { error: 'Rate limit exceeded' })
  })

  it('a refused new password throws the rule it breaks, else a refused request', async () => {
    const refusal = type => answer(422, { detail: [{ type, loc: ['body', 'new_password'] }] })

    fetchApiResponse.mockResolvedValueOnce(refusal('password_no_upper'))
    await expect(useAuth().changePassword('old-one', 'new-one')).rejects.toThrow(
      'password_no_upper',
    )
    fetchApiResponse.mockResolvedValueOnce(refusal('missing'))
    await expect(useAuth().changePassword('old-one', 'new-one')).rejects.toThrow(
      'validation_failed',
    )
  })

  it('a password change answered by a page that is not JSON is not a success', async () => {
    fetchApiResponse.mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => {
        throw new SyntaxError('Unexpected token <')
      },
    })

    await expect(useAuth().changePassword('old-one', 'new-one')).rejects.toThrow('unexpected')
  })

  it('a changed password opens another session on this page, a refused one does not', async () => {
    const { changePassword, sessionRenewals } = useAuth()
    const before = sessionRenewals.value

    fetchApiResponse.mockResolvedValueOnce(answer(400, { detail: 'current_password_invalid' }))
    await changePassword('old-one', 'new-one').catch(() => {})
    expect(sessionRenewals.value).toBe(before)

    fetchApiResponse.mockResolvedValueOnce({ ...answer(200, { success: true }), ok: true })
    await changePassword('old-one', 'new-one')
    expect(sessionRenewals.value).toBe(before + 1)
  })

  it('a password change answered by a proxy error page reads as its status', async () => {
    fetchApiResponse.mockResolvedValue({
      ok: false,
      status: 502,
      json: async () => {
        throw new SyntaxError('Unexpected token <')
      },
    })

    await expect(useAuth().changePassword('old-one', 'new-one')).rejects.toThrow('http_502')
  })
})

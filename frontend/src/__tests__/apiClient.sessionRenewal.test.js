/**
 * fetchApiResponse after a 401: the portal session of a signed-in admin is opened
 * again (/enter) and the call made once more; whoever is signed in no longer is sent
 * to the login page, and the call throws. The chat reconnect relies on both.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { SESSION_ENDED } from '@/composables/apiClient'
import { STORAGE_KEYS } from '@/constants/storage'

const PORTAL_CALL = '/api/portal/chat/unread'

describe('fetchApiResponse — expired session', () => {
  let fetchApiResponse
  let calls
  let fakeLocation

  function answerWith(...statuses) {
    const queue = [...statuses]
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url, options) => {
        calls.push(`${options?.method || 'GET'} ${url}`)
        const status = queue.shift()
        return { status, ok: status >= 200 && status < 300 }
      }),
    )
  }

  beforeEach(async () => {
    // A page leaves for the sign-in once: a new one for each test.
    vi.resetModules()
    ;({ fetchApiResponse } = await import('@/composables/apiClient'))
    calls = []
    sessionStorage.clear()
    fakeLocation = { pathname: '/portal/requests', search: '?tab=open', href: '' }
    vi.stubGlobal('location', fakeLocation)
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('renews an admin portal session through /enter and retries the call', async () => {
    answerWith(401, 200, 200)

    const res = await fetchApiResponse(PORTAL_CALL)

    expect(res.status).toBe(200)
    expect(calls).toEqual([
      `GET ${PORTAL_CALL}`,
      'POST /api/portal/admin/requests/enter',
      `GET ${PORTAL_CALL}`,
    ])
    expect(fakeLocation.href).toBe('')
  })

  it.each([
    ['the portal session cannot be reopened', [401, 401]],
    ['its way in is closed to them', [401, 403]],
    ['the reopened session is refused too', [401, 200, 401]],
  ])('throws and leaves for the login page when %s', async (_, statuses) => {
    answerWith(...statuses)

    await expect(fetchApiResponse(PORTAL_CALL)).rejects.toThrow(SESSION_ENDED)

    expect(calls).toHaveLength(statuses.length)
    expect(fakeLocation.href).toMatch(/^\/login\?redirect=/)
  })

  it.each([
    ['the portal session cannot be reopened for now', [401, 429]],
    ['the server restarts meanwhile', [401, 503]],
  ])('stays, and gives the caller that answer, when %s', async (_, statuses) => {
    answerWith(...statuses)

    const res = await fetchApiResponse(PORTAL_CALL)

    expect(res.status).toBe(statuses.at(-1))
    expect(calls).toHaveLength(statuses.length)
    expect(fakeLocation.href).toBe('')
    expect(sessionStorage.getItem(STORAGE_KEYS.SESSION_EXPIRED)).toBeNull()
  })

  it('leaves at once from the administration: nothing there opens a session again', async () => {
    fakeLocation.pathname = '/scheduler'
    fakeLocation.search = ''
    answerWith(401)

    await expect(fetchApiResponse('/api/scheduler/tasks')).rejects.toThrow(SESSION_ENDED)

    expect(calls).toEqual(['GET /api/scheduler/tasks'])
    expect(fakeLocation.href).toBe('/login?redirect=%2Fscheduler')
  })

  it('asks once only when the caller wants no second try', async () => {
    answerWith(401)

    const res = await fetchApiResponse(PORTAL_CALL, { retryOn401: false, redirectOn401: false })

    expect([res.status, calls.length]).toEqual([401, 1])
  })

  it('hands the 401 to a caller that asked for no redirect', async () => {
    answerWith(401, 401)

    const res = await fetchApiResponse(PORTAL_CALL, { redirectOn401: false })

    expect(res.status).toBe(401)
    expect(fakeLocation.href).toBe('')
  })

  it('brings a member whose session ended back to this page after the sign-in', async () => {
    answerWith(401, 401)

    await expect(fetchApiResponse(PORTAL_CALL)).rejects.toThrow(SESSION_ENDED)

    expect(calls).toEqual([`GET ${PORTAL_CALL}`, 'POST /api/portal/admin/requests/enter'])
    expect(fakeLocation.href).toBe(
      `/login?redirect=${encodeURIComponent('/portal/requests?tab=open')}`,
    )
    expect(sessionStorage.getItem(STORAGE_KEYS.SESSION_EXPIRED)).toBe('1')
  })

  it('leaves a sign-out its own page when a call still running gets a 401', async () => {
    const { openSignInPage } = await import('@/utils/signInPage')
    openSignInPage('/login?logged_out=1')
    answerWith(401, 401)

    await expect(fetchApiResponse(PORTAL_CALL)).rejects.toThrow(SESSION_ENDED)

    expect(fakeLocation.href).toBe('/login?logged_out=1')
    expect(sessionStorage.getItem(STORAGE_KEYS.SESSION_EXPIRED)).toBeNull()
  })
})

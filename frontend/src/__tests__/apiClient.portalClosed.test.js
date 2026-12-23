/**
 * The portal goes into maintenance while a page is open: the first call it refuses
 * takes the member to the waiting page.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { SESSION_ENDED, fetchApiResponse } from '@/composables/apiClient'

const BELL = '/api/portal/notifications'
let page

function answers(status, body) {
  vi.stubGlobal(
    'fetch',
    vi.fn(async () => new Response(JSON.stringify(body), { status })),
  )
}

describe('fetchApiResponse — portal in maintenance', () => {
  beforeEach(() => {
    page = { pathname: '/portal/lists', search: '', assign: vi.fn() }
    vi.stubGlobal('location', page)
  })
  afterEach(() => vi.unstubAllGlobals())

  it('leaves for the waiting page, and the caller has nothing to say', async () => {
    answers(403, { detail: 'maintenance' })

    await expect(fetchApiResponse(BELL)).rejects.toThrow(SESSION_ENDED)

    expect(page.assign.mock.calls).toEqual([['/portal/maintenance']])
  })

  it('stays on the waiting page, and hands the refusal over', async () => {
    page.pathname = '/portal/maintenance'
    answers(403, { detail: 'maintenance' })

    const res = await fetchApiResponse(BELL)

    expect([res.status, await res.json()]).toEqual([403, { detail: 'maintenance' }])
    expect(page.assign).not.toHaveBeenCalled()
  })

  it.each([
    ['another refusal', BELL, 403, { detail: 'permission_denied:can_chat' }],
    ['a refusal that is not JSON', BELL, 403, undefined],
    ['the refusal of a sign-in', '/api/auth/portal-login', 403, { detail: 'maintenance' }],
    ['an answer', BELL, 200, { detail: 'maintenance' }],
  ])('leaves %s to its caller', async (_, url, status, body) => {
    answers(status, body)

    const res = await fetchApiResponse(url)

    expect(res.status).toBe(status)
    expect(await res.text()).toBe(JSON.stringify(body) ?? '')
    expect(page.assign).not.toHaveBeenCalled()
  })
})

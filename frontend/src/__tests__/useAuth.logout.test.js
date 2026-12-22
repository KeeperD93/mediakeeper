/**
 * Signing out: confirmed by the server, the account goes from this page; refused, lost
 * on the way or answered by something else, the session stands and so does the page.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/composables/useApi', () => ({
  fetchApiResponse: vi.fn(),
  useApi: () => ({ apiPut: vi.fn(), loading: { value: false }, error: { value: null } }),
}))

import { fetchApiResponse } from '@/composables/useApi'
import { usePortalAuth } from '@/composables/portal/usePortalAuth'
import { useAuth } from '@/composables/useAuth'
import { STORAGE_KEYS } from '@/constants/storage'

const ALICE = { id: 101, display_name: 'Alice' }
const answer = (status, body) => ({ status, ok: status < 400, json: async () => body })
const notJson = status => ({
  status,
  ok: status < 400,
  json: async () => {
    throw new SyntaxError('Unexpected token <')
  },
})
const announced = () => sessionStorage.getItem(STORAGE_KEYS.JUST_LOGGED_OUT)

beforeEach(() => {
  sessionStorage.clear()
  vi.spyOn(console, 'error').mockImplementation(() => {})
  usePortalAuth().setPortalAuth(ALICE)
})

afterEach(() => vi.restoreAllMocks())

describe('useAuth.logout', () => {
  it('lets the account go once the server has confirmed', async () => {
    fetchApiResponse.mockResolvedValueOnce(answer(200, { success: true }))

    await expect(useAuth().logout()).resolves.toBe(true)

    expect(usePortalAuth().profile.value).toBeNull()
    expect(announced()).toBe('1')
  })

  it.each([
    ['refuses', () => Promise.resolve(answer(403, { detail: 'csrf_token_invalid' }))],
    ['is overloaded', () => Promise.resolve(answer(429, { error: 'Rate limit exceeded' }))],
    ['is restarting', () => Promise.resolve(notJson(502))],
    ['is hidden behind another page', () => Promise.resolve(notJson(200))],
    ['cannot be reached', () => Promise.reject(new TypeError('Failed to fetch'))],
  ])('keeps the account and announces nothing when the server %s', async (_, reply) => {
    fetchApiResponse.mockImplementationOnce(reply)

    await expect(useAuth().logout()).resolves.toBe(false)

    expect(usePortalAuth().profile.value).toEqual(ALICE)
    expect(announced()).toBeNull()
  })
})

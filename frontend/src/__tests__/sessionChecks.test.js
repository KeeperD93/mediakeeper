/**
 * The two session checks: yes, no, or no telling. A server that is busy or down for a
 * moment says nothing about the session, and an account already known stays.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/composables/useApi', () => ({
  fetchApiResponse: vi.fn(),
  useApi: () => ({ apiPut: vi.fn(), loading: { value: false }, error: { value: null } }),
}))
vi.mock('@/composables/handle429', () => ({ rateLimitCode: vi.fn(), parseRetryAfter: vi.fn() }))

import { fetchApiResponse } from '@/composables/useApi'
import { usePortalAuth } from '@/composables/portal/usePortalAuth'
import { useAuth } from '@/composables/useAuth'

const ALICE = { id: 101, display_name: 'Alice' }
const answer = (status, body = {}) => ({ status, ok: status < 400, json: async () => body })
const NO_TELLING = [
  ['is overloaded', () => Promise.resolve(answer(429))],
  ['is restarting', () => Promise.resolve(answer(503))],
  ['cannot be reached', () => Promise.reject(new TypeError('Failed to fetch'))],
]

describe('checkPortalAuth', () => {
  beforeEach(() => usePortalAuth().setPortalAuth(ALICE))

  it.each(NO_TELLING)(
    'cannot tell, and keeps the account, when the server %s',
    async (_, reply) => {
      fetchApiResponse.mockImplementationOnce(reply)

      await expect(usePortalAuth().checkPortalAuth()).resolves.toBeNull()
      expect(usePortalAuth().profile.value).toEqual(ALICE)
    },
  )

  it('lets the account go on a refusal', async () => {
    fetchApiResponse.mockResolvedValueOnce(answer(401))

    await expect(usePortalAuth().checkPortalAuth()).resolves.toBe(false)
    expect(usePortalAuth().profile.value).toBeNull()
  })
})

describe('checkAuth', () => {
  beforeEach(async () => {
    fetchApiResponse.mockResolvedValueOnce(answer(200, { username: 'admin' }))
    await useAuth().checkAuth()
  })

  it.each(NO_TELLING)(
    'cannot tell, and keeps the account, when the server %s',
    async (_, reply) => {
      fetchApiResponse.mockImplementationOnce(reply)

      await expect(useAuth().checkAuth()).resolves.toBeNull()
      expect(useAuth().isAuthenticated.value).toBe(true)
    },
  )

  it('lets the account go on a refusal', async () => {
    fetchApiResponse.mockResolvedValueOnce(answer(401))

    await expect(useAuth().checkAuth()).resolves.toBe(false)
    expect(useAuth().isAuthenticated.value).toBe(false)
  })
})

/**
 * The portal session check shows the shared rate-limit toast only when the
 * server gave no reason of its own.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'

const h = vi.hoisted(() => ({
  fetchApiResponse: vi.fn(),
  showToast: vi.fn(),
  onScreen: { value: [] },
}))

vi.mock('@/composables/useApi', () => ({
  fetchApiResponse: h.fetchApiResponse,
  useApi: () => ({ apiPut: vi.fn(), loading: { value: false }, error: { value: null } }),
}))
vi.mock('@/composables/useToast', () => ({
  useToast: () => ({ toasts: h.onScreen, showToast: h.showToast }),
}))

import { usePortalAuth } from '@/composables/portal/usePortalAuth'

const answer429 = body => ({
  ok: false,
  status: 429,
  headers: new Headers(),
  json: async () => body,
})

describe('usePortalAuth — rate limit', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    h.onScreen.value = []
    usePortalAuth().clearPortalAuth()
  })

  it('keeps a signed-in member signed in', async () => {
    const auth = usePortalAuth()
    auth.setPortalAuth({ username: 'alice' })
    h.fetchApiResponse.mockResolvedValue(answer429({ error: 'Rate limit exceeded' }))

    expect(await auth.checkPortalAuth()).toBeNull()
    expect(auth.isPortalAuth.value).toBe(true)
    expect(auth.profile.value).toEqual({ username: 'alice' })
  })

  it('still signs a member out when the server refuses the session', async () => {
    const auth = usePortalAuth()
    auth.setPortalAuth({ username: 'alice' })
    h.fetchApiResponse.mockResolvedValue({ ok: false, status: 401, json: async () => ({}) })

    expect(await auth.checkPortalAuth()).toBe(false)
    expect(auth.profile.value).toBeNull()
  })

  it('shows the shared toast when the server gives no reason', async () => {
    h.fetchApiResponse.mockResolvedValue(answer429({ error: 'Rate limit exceeded' }))

    expect(await usePortalAuth().checkPortalAuth()).toBeNull()
    expect(h.showToast).toHaveBeenCalledTimes(1)
  })

  it("leaves the server's own reason to the caller", async () => {
    h.fetchApiResponse.mockResolvedValue(answer429({ detail: 'login_blocked' }))

    expect(await usePortalAuth().checkPortalAuth()).toBeNull()
    expect(h.showToast).not.toHaveBeenCalled()
  })
})

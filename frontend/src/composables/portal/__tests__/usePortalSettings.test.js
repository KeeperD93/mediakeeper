/** The settings page's form: the live check of the username it relies on. */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { effectScope } from 'vue'

const apiGet = vi.fn()
vi.mock('@/composables/useApi', () => ({
  fetchApiResponse: vi.fn(),
  useApi: () => ({
    apiGet,
    apiPut: vi.fn(),
    apiDelete: vi.fn(),
    apiFetch: vi.fn(),
    loading: { value: false },
    error: { value: null },
  }),
}))

import { usePortalAuth } from '@/composables/portal/usePortalAuth'
import { usePortalSettings } from '@/composables/portal/usePortalSettings'

let scope
function settings() {
  scope = effectScope()
  return scope.run(() => usePortalSettings())
}

beforeEach(() => {
  vi.useFakeTimers()
  apiGet.mockReset()
  usePortalAuth().setPortalAuth({ display_name: 'Alice', bio: '' })
})
afterEach(() => {
  scope?.stop()
  usePortalAuth().clearPortalAuth()
  vi.useRealTimers()
})

describe('usePortalSettings, live check of the username', () => {
  it('keeps the verdict of the last name typed when the answers cross', async () => {
    const answers = []
    apiGet.mockImplementation(() => new Promise(resolve => answers.push(resolve)))
    const { usernameCheck, checkUsername } = settings()

    checkUsername('Bob')
    await vi.advanceTimersByTimeAsync(400)
    checkUsername('Bobby')
    await vi.advanceTimersByTimeAsync(400)
    answers[1]({ available: true, reason: 'free', suggestions: [] })
    await vi.advanceTimersByTimeAsync(0)
    answers[0]({ available: false, reason: 'taken', suggestions: ['Bob2'] })
    await vi.advanceTimersByTimeAsync(0)

    expect(usernameCheck).toMatchObject({ pending: false, reason: 'free', suggestions: [] })
  })

  it('shows every free name the server proposes', async () => {
    const suggestions = ['Bob2', 'Bob3', 'Bob4', 'Bob5', 'Bob6']
    apiGet.mockResolvedValue({ available: false, reason: 'taken', suggestions })
    const { usernameCheck, checkUsername } = settings()

    checkUsername('Bob')
    await vi.advanceTimersByTimeAsync(400)
    expect(usernameCheck.suggestions).toEqual(suggestions)
  })
})

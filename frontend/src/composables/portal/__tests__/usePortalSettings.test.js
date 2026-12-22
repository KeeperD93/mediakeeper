/** The settings page's form: the live check of the username, and what a save leaves. */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { effectScope } from 'vue'

const apiGet = vi.fn()
const apiPut = vi.fn()
vi.mock('@/composables/useApi', () => ({
  fetchApiResponse: vi.fn(),
  useApi: () => ({
    apiGet,
    apiPut,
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
  apiPut.mockReset()
  usePortalAuth().setPortalAuth({ display_name: 'Alice', bio: '' })
})
afterEach(() => {
  scope?.stop()
  usePortalAuth().clearPortalAuth()
  vi.useRealTimers()
})

describe('usePortalSettings, save', () => {
  it('shows the name as the server stored it, with nothing left to save', async () => {
    apiPut.mockResolvedValue({ display_name: 'Bobby', bio: '' })
    const { form, dirty, save } = settings()

    form.display_name = '  Bobby '
    expect(dirty.value).toBe(true)
    expect((await save()).ok).toBe(true)

    expect(apiPut).toHaveBeenCalledWith('/api/portal/profiles/me', { display_name: '  Bobby ' })
    expect(form.display_name).toBe('Bobby')
    expect(dirty.value).toBe(false)
  })

  it('keeps what is typed while the save is under way', async () => {
    let answer
    apiPut.mockReturnValue(new Promise(resolve => (answer = resolve)))
    const { form, dirty, save } = settings()

    form.bio = 'Hello'
    const saved = save()
    form.bio = 'Hello there'
    answer({ display_name: 'Alice', bio: 'Hello' })
    await saved

    expect(form.bio).toBe('Hello there')
    expect(dirty.value).toBe(true)
  })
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

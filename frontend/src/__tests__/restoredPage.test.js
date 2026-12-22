/**
 * A page brought back by the browser's Back button: as it was for the session that left
 * it, loaded again for any other, and never shown in between.
 */
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'

const session = vi.hoisted(() => ({ token: '', leaving: false }))
vi.mock('@/composables/apiClient', () => ({ getCsrfToken: () => session.token }))
vi.mock('@/utils/signInPage', () => ({ isLeavingForSignIn: () => session.leaving }))

import { guardRestoredPage } from '@/utils/restoredPage'

const reload = vi.fn()
const leave = () => window.dispatchEvent(new Event('pagehide'))
const comeBack = (persisted = true) =>
  window.dispatchEvent(Object.assign(new Event('pageshow'), { persisted }))
const hidden = () => document.documentElement.style.opacity === '0'

beforeAll(() => guardRestoredPage())

beforeEach(() => {
  reload.mockReset()
  vi.stubGlobal('location', { reload })
  session.token = 'alice-session'
  session.leaving = false
})

afterEach(() => {
  vi.unstubAllGlobals()
  document.documentElement.style.opacity = ''
})

describe('guardRestoredPage', () => {
  it('gives the page back as it was to the same session', () => {
    leave()
    expect(hidden()).toBe(true)

    comeBack()

    expect(hidden()).toBe(false)
    expect(reload).not.toHaveBeenCalled()
  })

  it.each([
    ['another account signed in', () => (session.token = 'bob-session')],
    ['nobody is signed in any more', () => (session.token = '')],
    ['the page itself was leaving for the sign-in', () => (session.leaving = true)],
  ])('loads it again, unseen, when %s', (_, change) => {
    leave()
    change()

    comeBack()

    expect(reload).toHaveBeenCalledOnce()
    expect(hidden()).toBe(true)
  })

  it('loads a page left without a session again', () => {
    session.token = ''
    leave()

    comeBack()

    expect(reload).toHaveBeenCalledOnce()
  })

  it('leaves a page that has just loaded alone', () => {
    comeBack(false)

    expect(reload).not.toHaveBeenCalled()
    expect(hidden()).toBe(false)
  })
})

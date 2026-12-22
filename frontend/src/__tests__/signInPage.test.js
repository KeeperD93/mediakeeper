/**
 * Leaving for the sign-in page: a full load, so nothing an account left in memory
 * reaches the next one, not even through the browser's Back button.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

let fakeLocation
let signInPage

const restored = persisted => Object.assign(new Event('pageshow'), { persisted })

beforeEach(async () => {
  vi.resetModules()
  fakeLocation = { href: '', reload: vi.fn() }
  vi.stubGlobal('location', fakeLocation)
  signInPage = await import('@/utils/signInPage')
})

afterEach(() => {
  vi.unstubAllGlobals()
  document.body.innerHTML = ''
})

describe('openSignInPage', () => {
  it('loads the address, and says from then on that the page is leaving', () => {
    expect(signInPage.isLeavingForSignIn()).toBe(false)

    signInPage.openSignInPage('/login?logged_out=1')

    expect(fakeLocation.href).toBe('/login?logged_out=1')
    expect(signInPage.isLeavingForSignIn()).toBe(true)
  })

  it('starts the same load again when the browser stopped it', () => {
    signInPage.openSignInPage('/login?logged_out=1')
    fakeLocation.href = ''

    signInPage.openSignInPage()

    expect(fakeLocation.href).toBe('/login?logged_out=1')
  })

  it('leaves an empty page behind, loaded again if Back brings it from memory', () => {
    document.body.innerHTML = '<main>Alice</main>'
    signInPage.openSignInPage('/login?logged_out=1')
    expect(document.body.textContent).toBe('Alice')

    window.dispatchEvent(new Event('pagehide'))
    expect(document.body.textContent).toBe('')

    window.dispatchEvent(restored(false))
    expect(fakeLocation.reload).not.toHaveBeenCalled()
    window.dispatchEvent(restored(true))
    expect(fakeLocation.reload).toHaveBeenCalled()
  })
})

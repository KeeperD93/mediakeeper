/**
 * Leaving for the sign-in page: a full load, so nothing an account left in memory
 * reaches the next one.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

let fakeLocation
let signInPage

beforeEach(async () => {
  vi.resetModules()
  fakeLocation = { href: '' }
  vi.stubGlobal('location', fakeLocation)
  signInPage = await import('@/utils/signInPage')
})

afterEach(() => vi.unstubAllGlobals())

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

  it('goes to an address settled earlier, and lets the page live again if it stays', () => {
    signInPage.chooseSignInPage('/login?redirect=/portal')
    expect(signInPage.isLeavingForSignIn()).toBe(true)
    expect(fakeLocation.href).toBe('')

    signInPage.openSignInPage()
    expect(fakeLocation.href).toBe('/login?redirect=/portal')

    signInPage.stayOnPage()
    expect(signInPage.isLeavingForSignIn()).toBe(false)
  })
})

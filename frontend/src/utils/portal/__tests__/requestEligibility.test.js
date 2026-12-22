import { describe, it, expect } from 'vitest'
import { adultRefusal, canRequest } from '@/utils/portal/requestEligibility'

describe('canRequest', () => {
  it('allows a title nobody requested yet', () => {
    expect(canRequest(null, null)).toBe(true)
    expect(canRequest(undefined, 'partial')).toBe(true)
  })

  it('allows a new request after a rejection', () => {
    expect(canRequest('rejected', null)).toBe(true)
  })

  it('freezes a pending or approved request', () => {
    expect(canRequest('pending', 'partial')).toBe(false)
    expect(canRequest('approved', null)).toBe(false)
  })

  it('allows a served series that still misses episodes', () => {
    expect(canRequest('available', 'partial')).toBe(true)
  })

  it('refuses a served title Emby fully holds', () => {
    expect(canRequest('available', 'full')).toBe(false)
  })

  it('allows a served title that is not in Emby (marked by mistake or removed)', () => {
    expect(canRequest('available', null)).toBe(true)
  })

  it('refuses a blacklisted title', () => {
    expect(canRequest('blacklisted', 'partial')).toBe(false)
  })
})

describe('adultRefusal', () => {
  const adult = { isAdult: true, isAdmin: false, allowAdultRequests: true, hideAdult: false }

  it('lets a member who shows adult content request it once the admin allows it', () => {
    expect(adultRefusal(adult)).toBe('')
  })

  it('refuses every member while the admin setting is off', () => {
    expect(adultRefusal({ ...adult, allowAdultRequests: false })).toBe('adult_requests_disabled')
    expect(adultRefusal({ ...adult, allowAdultRequests: false, hideAdult: true })).toBe(
      'adult_requests_disabled',
    )
  })

  it('refuses a member who hides adult content, and says it is their own setting', () => {
    expect(adultRefusal({ ...adult, hideAdult: true })).toBe('adult_content_hidden')
  })

  it('never refuses an admin', () => {
    expect(
      adultRefusal({ ...adult, isAdmin: true, allowAdultRequests: false, hideAdult: true }),
    ).toBe('')
  })

  it('has nothing to say about any other title', () => {
    expect(
      adultRefusal({ ...adult, isAdult: false, allowAdultRequests: false, hideAdult: true }),
    ).toBe('')
  })
})

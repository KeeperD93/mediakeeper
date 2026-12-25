/** The country guessed from the browser, and the list it is picked from. */
import { describe, it, expect } from 'vitest'
import { COUNTRY_CODES } from '@/constants/countries'
import { browserCountry, countryRows } from '@/utils/instanceCountry'

describe('browserCountry', () => {
  it.each([
    ['Europe/Paris', ['fr-FR'], 'FR'],
    ['Europe/Berlin', ['de'], 'DE'],
    ['America/Chicago', ['en-US'], 'US'],
    ['Asia/Tokyo', ['ja-JP'], 'JP'],
    // Read in the language of another country.
    ['Europe/Paris', ['en-US', 'en'], 'FR'],
    ['America/Toronto', ['fr-FR'], 'CA'],
  ])('in %s, reading %j, is %s', (zone, languages, country) => {
    expect(browserCountry(zone, languages)).toBe(country)
  })

  it('reads the languages when the zone is nowhere', () => {
    expect(browserCountry('UTC', ['de', 'de-AT', 'en-US'])).toBe('AT')
    expect(browserCountry('Etc/GMT+7', ['es-419', 'es-MX'])).toBe('MX')
  })

  it('does not guess a country from a bare language', () => {
    expect(browserCountry('UTC', ['fr', 'en'])).toBe('')
    expect(browserCountry('UTC', [])).toBe('')
  })
})

describe('countryRows', () => {
  it('names every country in the language of the reader, in its order', () => {
    const french = countryRows('fr')
    expect(french).toHaveLength(COUNTRY_CODES.length)
    expect(french.find(row => row.code === 'DE').label).toBe('Allemagne')
    expect(french.slice(0, 3).map(row => row.label)).toEqual([
      'Afghanistan',
      'Afrique du Sud',
      'Albanie',
    ])
    expect(countryRows('en').find(row => row.code === 'DE').label).toBe('Germany')
  })

  it('has a name for each', () => {
    expect(countryRows('en').filter(row => row.label === row.code)).toEqual([])
  })
})

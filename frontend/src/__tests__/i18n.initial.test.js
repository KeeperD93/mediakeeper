/** The language of the first page, before anybody chose one. */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

async function firstLanguage(browser, saved) {
  vi.resetModules()
  localStorage.clear()
  if (saved) localStorage.setItem('mediakeeper_locale', saved)
  vi.spyOn(navigator, 'language', 'get').mockReturnValue(browser)
  return (await import('@/i18n')).getLocale()
}

describe('first language', () => {
  beforeEach(() => vi.restoreAllMocks())
  afterEach(() => localStorage.clear())

  it.each([
    ['fr-CA', 'fr'],
    ['en-GB', 'en'],
    ['de-DE', 'en'],
    ['ja-JP', 'en'],
    ['', 'en'],
  ])('a browser in %s opens in %s', async (browser, language) => {
    expect(await firstLanguage(browser)).toBe(language)
  })

  it('keeps the one already chosen', async () => {
    expect(await firstLanguage('de-DE', 'fr')).toBe('fr')
  })
})

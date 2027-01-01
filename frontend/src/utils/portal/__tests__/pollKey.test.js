/** The key a browser proves its anonymous answers with: one for each account, kept, never lost on the way. */
import { afterEach, expect, it, vi } from 'vitest'
import { ensurePollKey, pollKey } from '../pollKey'

afterEach(() => {
  vi.restoreAllMocks()
  localStorage.clear()
})

it('draws one key for each account, and gives the same one again', () => {
  expect(pollKey(1)).toBeNull()
  const key = ensurePollKey(1)
  expect(key).toMatch(/^[0-9a-f]{32}$/)
  expect(ensurePollKey(1)).toBe(key)
  expect(ensurePollKey(2)).not.toBe(key)
  expect(localStorage.getItem('mk_poll_key_1')).toBe(key)
})

it('draws it without what only HTTPS gives a browser', () => {
  vi.stubGlobal('crypto', { getRandomValues: crypto.getRandomValues.bind(crypto) })
  expect(ensurePollKey(3)).toMatch(/^[0-9a-f]{32}$/)
  vi.unstubAllGlobals()
})

it('takes nothing for a key that is not one', () => {
  localStorage.setItem('mk_poll_key_4', 'spoilt')
  expect(pollKey(4)).toBeNull()
  expect(ensurePollKey(4)).toMatch(/^[0-9a-f]{32}$/)
})

it('keeps it for as long as the page lives when the browser refuses to', () => {
  const refuses = () => {
    throw new DOMException('refused', 'SecurityError')
  }
  vi.spyOn(Storage.prototype, 'getItem').mockImplementation(refuses)
  vi.spyOn(Storage.prototype, 'setItem').mockImplementation(refuses)
  const key = ensurePollKey(5)
  expect(pollKey(5)).toBe(key)
})

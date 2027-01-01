import { describe, expect, it } from 'vitest'

import { applyLocaleEphemeral } from '@/i18n'
import { formatBytes, gigabyteUnit, GIGABYTE } from '@/utils/bytes'

// French puts a space of its own between a number and its unit.
const plain = text => text.replace(/\s/g, ' ')

describe.each([
  ['fr', '0 Mo', '37 octets', '1,9 Go', '512 ko', '2 To', 'Go'],
  ['en', '0 MB', '37 bytes', '1.9 GB', '512 kB', '2 TB', 'GB'],
])('sizes in %s', (locale, none, bytes, gigabytes, kilobytes, terabytes, unit) => {
  it('are written with its units and its decimals', () => {
    applyLocaleEphemeral(locale)
    expect(plain(formatBytes(0))).toBe(none)
    expect(plain(formatBytes(undefined))).toBe(none)
    expect(plain(formatBytes(37))).toBe(bytes)
    expect(plain(formatBytes(2e9))).toBe(gigabytes)
    expect(plain(formatBytes(512 * 1024))).toBe(kilobytes)
    expect(plain(formatBytes(2048 * GIGABYTE))).toBe(terabytes)
    expect(gigabyteUnit()).toBe(unit)
  })
})

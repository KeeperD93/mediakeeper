import { getLocale } from '@/i18n'

const UNITS = ['byte', 'kilobyte', 'megabyte', 'gigabyte', 'terabyte']
const MEGABYTE = 2

export const GIGABYTE = 1024 ** 3

/** A size in the language of the interface: « 1,9 Go » in French, "1.9 GB" in English. */
export function formatBytes(bytes) {
  let value = bytes || 0
  // Nothing at all is nought megabytes: a size here is that of a file, or of many.
  let unit = value ? 0 : MEGABYTE
  while (value >= 1024 && unit < UNITS.length - 1) {
    value /= 1024
    unit += 1
  }
  return new Intl.NumberFormat(getLocale(), {
    style: 'unit',
    unit: UNITS[unit],
    // Abbreviated, bytes have no plural in English: "512 byte".
    unitDisplay: unit > 0 ? 'short' : 'long',
    maximumFractionDigits: unit > 0 ? 1 : 0,
  }).format(value)
}

/** The unit alone, next to a field: « Go », "GB". */
export const gigabyteUnit = () =>
  new Intl.NumberFormat(getLocale(), { style: 'unit', unit: 'gigabyte', unitDisplay: 'short' })
    .formatToParts(1)
    .find(part => part.type === 'unit').value

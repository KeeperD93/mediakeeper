import { getLocale } from '@/i18n'
import { toDate } from '@/utils/format'

/**
 * Locale-aware date/time formatting. Every call uses the app's active locale
 * (`getLocale`) instead of the browser default, so month/day names follow the
 * language chosen in MediaKeeper. Accepts a `Date` or any value the API gives,
 * a day without an hour included (`toDate`).
 */
export const localizedDate = (value, options) =>
  toDate(value).toLocaleDateString(getLocale(), options)

export const localizedTime = (value, options) =>
  toDate(value).toLocaleTimeString(getLocale(), options)

export const localizedDateTime = (value, options) =>
  toDate(value).toLocaleString(getLocale(), options)

/** A day given without an hour (`2027-03-10`), written out: no time zone shifts it. */
export const localizedDay = day =>
  localizedDate(day, { day: 'numeric', month: 'long', year: 'numeric' })

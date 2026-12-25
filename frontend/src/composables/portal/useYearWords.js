import { useI18n } from 'vue-i18n'
import { localizedDate, localizedTime } from '@/utils/datetime'
import { capitalize } from '@/utils/formatIntlLabel'
import { localizedNumber } from '@/utils/localizedNumber'

const scope = 'portal.wrapped.scenes'
// Any Monday: the days of the week are told from it.
const MONDAY = 1

/** The times, days and months of the year in review, in the language of the reader. */
export function useYearWords() {
  const { t } = useI18n()

  /** « 7 h 40 », « 12 min », « 292 h ». */
  function time(minutes) {
    const hours = Math.floor(minutes / 60)
    const left = minutes % 60
    if (!hours) return t(`${scope}.time.minutes`, { m: left })
    // Past a day, the minutes say nothing more.
    const h = localizedNumber(hours)
    if (!left || hours >= 24) return t(`${scope}.time.hours`, { h })
    return t(`${scope}.time.hoursMinutes`, { h, m: String(left).padStart(2, '0') })
  }
  /** « 2 septembre », of a date or of the ISO day the server gave. */
  const day = date =>
    // French alone gives the first of a month its ordinal, and `Intl` does not know.
    localizedDate(date, { day: 'numeric', month: 'long' }).replace(/^1 (?=\p{L})/u, '1er ')
  /** Of `year`, its days counted from 0. */
  const dayOfYear = (year, number) => day(new Date(year, 0, 1 + number))
  /** From 1 to 12. */
  const month = number => localizedDate(new Date(2024, number - 1, 1), { month: 'long' })
  /** Monday is 0. */
  const weekday = (number, form = 'long') =>
    localizedDate(new Date(2024, 0, MONDAY + number), { weekday: form })
  const hour = number => localizedTime(new Date(2024, 0, 1, number), { hour: 'numeric' })
  /** « 12 films », whose number agrees with its word. */
  const counted = (key, n) => t(`${scope}.count.${key}`, { n: localizedNumber(n) }, n)

  return {
    time,
    dayOfYear,
    day,
    month,
    monthTitle: n => capitalize(month(n)),
    weekday,
    hour,
    counted,
  }
}

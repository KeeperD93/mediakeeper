import { localizedNumber, signedNumber } from '@/utils/localizedNumber'

const scenes = 'portal.wrapped.scenes'
const scope = `${scenes}.records`

/**
 * The records of a year as `{ key, value, label }`: the figure in large, then what it is.
 * The server leaves out what nobody knows for certain, and there is no line for nought.
 */
export function recordsOf({ records, minutes }, t, { time, day, counted }) {
  const { streak, rewatched, first_title: first, year_before: before } = records
  const count = (key, value, label) => value && { key, value: localizedNumber(value), label }
  return [
    records.longest_session && {
      key: 'longest',
      value: time(records.longest_session),
      label: t(`${scope}.longest`),
    },
    streak && {
      key: 'streak',
      value: counted('days', streak.days),
      label: t(`${scope}.streak`, { from: day(streak.from), to: day(streak.to) }),
    },
    count('series', records.series_finished, t(`${scope}.seriesFinished`, records.series_finished)),
    before && change(before, t, minutes),
    rewatched && {
      key: 'rewatched',
      value: counted('times', rewatched.times),
      label: t(`${scope}.rewatched`, { title: rewatched.title.title }),
    },
    first && {
      key: 'first',
      value: day(first.day),
      label: t(`${scope}.firstTitle`, { title: first.title.title }),
    },
    count('requests', records.requests_served, t(`${scope}.requests`, records.requests_served)),
    records.evenings_held && {
      key: 'evenings',
      value: counted('evenings', records.evenings_held),
      label: t(`${scope}.eveningsHeld`, records.evenings_held),
    },
  ].filter(Boolean)
}

/** Against the year before: « +18 % ». */
function change({ year, minutes }, t, total) {
  const share = Math.round((100 * (total - minutes)) / minutes)
  const way = share > 0 ? 'more' : share < 0 ? 'less' : 'same'
  return {
    key: 'change',
    value: t(`${scenes}.percent`, { n: signedNumber(share) }),
    label: t(`${scope}.${way}`, { year }),
  }
}

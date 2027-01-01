/** What the scenes of the year in review work out of the figures the server gives. */

/** Every title the year names, once each, the favourites first: two series can bear one name. */
export function titlesOf(review) {
  const lines = [
    ...review.top_movies,
    ...review.top_series,
    ...review.months.flatMap(month => month.title ?? []),
  ]
  const known = new Map(
    lines.map(line => [`${line.media_type} ${line.tmdb_id ?? line.title}`, line]),
  )
  return [...known.values()]
}

/** The one most time went to, the first of them when several did. */
export const fullestMonth = months =>
  months.reduce((best, month) => (month.minutes > best.minutes ? month : best))

/** `{ day, hour, minutes }` of the fullest hour of the week, `null` without any. */
export function fullestHour(week) {
  let fullest = null
  week.forEach((hours, day) =>
    hours.forEach((minutes, hour) => {
      if (minutes > (fullest?.minutes ?? 0)) fullest = { day, hour, minutes }
    }),
  )
  return fullest
}

/** The same week, its hours by groups of `size`. */
export function groupHours(week, size) {
  return week.map(hours =>
    Array.from({ length: hours.length / size }, (_, i) =>
      hours.slice(i * size, (i + 1) * size).reduce((sum, minutes) => sum + minutes, 0),
    ),
  )
}

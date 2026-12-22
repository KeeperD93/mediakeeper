/**
 * Whether `at` falls between two hours of the day, all written HH:MM: the first one is in,
 * the last one out. A range that ends before it starts runs through midnight.
 */
export function isWithin(from, until, at) {
  return from < until ? from <= at && at < until : at >= from || at < until
}

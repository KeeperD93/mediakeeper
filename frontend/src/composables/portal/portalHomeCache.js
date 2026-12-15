/**
 * The Portal home's rows, kept for the tab.
 *
 * A reader coming back to the home used to watch it fill in again, row by row,
 * even seconds after leaving it. The rows of the last visit are kept here so
 * the home comes back as it was left, while a refresh runs in the background
 * and swaps in whatever changed.
 *
 * Never persisted: this dies with the tab. And it is only read back under the
 * conditions it was filled in — same reader, same language, same adult
 * setting — since each of those changes what the server would send. Under any
 * other conditions nothing is handed back, so one reader is never shown what
 * another was served; the rows themselves stay in memory until the next full
 * visit writes over them, or until something calls clearHomeCache.
 */

let kept = null

/** The conditions the rows depend on. Different key, different rows. */
export function homeCacheKey(profile, locale) {
  const reader = profile?.id ?? profile?.user_id ?? ''
  return `${reader}|${locale}|${profile?.hide_adult !== false}`
}

/** The rows kept for this key, or null: nothing kept, or kept for someone else. */
export function readHomeCache(key) {
  if (!kept || kept.key !== key) return null
  return kept
}

export function writeHomeCache(key, { rows, answered, heroTrendCount }) {
  kept = { key, rows, answered, heroTrendCount }
}

/** Drops what is kept. Used by tests; nothing calls it on logout yet. */
export function clearHomeCache() {
  kept = null
}

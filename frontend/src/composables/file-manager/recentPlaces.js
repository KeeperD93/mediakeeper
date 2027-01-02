/** The last folders files were sent to from this browser. */
const KEPT_AS = 'mk_file_manager_recents'
const KEPT = 5

export function readRecents() {
  try {
    const kept = JSON.parse(localStorage.getItem(KEPT_AS))
    return Array.isArray(kept) ? kept.filter(one => typeof one?.path === 'string') : []
  } catch {
    return []
  }
}

export function keepRecent({ place, path }) {
  const others = readRecents().filter(one => one.place !== place || one.path !== path)
  try {
    localStorage.setItem(KEPT_AS, JSON.stringify([{ place, path }, ...others].slice(0, KEPT)))
  } catch {
    /* silent: a browser that keeps nothing has no recent folders */
  }
}

/** The place where new series, or new films, were last put away. */
const usualKey = kind => `mk_file_manager_${kind}`
export function readUsual(kind) {
  try {
    return localStorage.getItem(usualKey(kind))
  } catch {
    return null
  }
}
export function keepUsual(kind, place) {
  try {
    localStorage.setItem(usualKey(kind), place)
  } catch {
    /* silent: asked again next time */
  }
}

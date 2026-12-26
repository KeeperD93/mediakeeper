/**
 * A `--portal-year-*` token as a canvas needs it: the words of its value. To read once: each
 * time, the browser first works out the styles of the whole page.
 */
export function yearToken(name) {
  const value = getComputedStyle(document.documentElement).getPropertyValue(`--portal-year-${name}`)
  return value.trim().split(/\s+/).filter(Boolean)
}

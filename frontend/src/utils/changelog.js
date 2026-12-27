import {
  CHANGELOG_KINDS,
  PAGE_NAME_MAX_CHARS,
  TOPIC_FALLBACK,
  TOPIC_MIN_LINES,
  TOPIC_ORDER,
  TOPIC_OTHERS,
  TOPIC_RULES,
} from '@/constants/changelog'

const PAGE_DASH = ' — '

/** Lower case, no accent, one space between words: « Jours d'affilée » reads `jours d affilee`. */
export const plainWords = text =>
  text
    .normalize('NFD')
    .replace(/\p{M}/gu, '')
    .toLowerCase()
    .replace(/[^\p{L}\p{N}]+/gu, ' ')
    .trim()

/** The topic of a page, from the first rule one of its words begins like. */
export function topicOf(page, side) {
  const words = ` ${plainWords(page)}`
  const rule = TOPIC_RULES[side].find(one => one.words.some(word => words.includes(` ${word}`)))
  return rule?.id ?? TOPIC_FALLBACK
}

/** « Page — text », as the changelog writes a line. One that names no page keeps its words whole. */
export function readLine(raw, side) {
  const dash = raw.indexOf(PAGE_DASH)
  const page = dash > 0 && dash <= PAGE_NAME_MAX_CHARS ? raw.slice(0, dash) : ''
  const text = page ? raw.slice(dash + PAGE_DASH.length) : raw
  return {
    page,
    text: text.charAt(0).toLocaleUpperCase() + text.slice(1),
    topic: topicOf(page || raw.slice(0, PAGE_NAME_MAX_CHARS), side),
  }
}

/** Every line of one side of a version, the kinds in the order they are read. */
export function linesOf(categories, side) {
  const byKind = Object.fromEntries(
    Object.entries(categories ?? {}).map(([name, lines]) => [name.toLowerCase(), lines]),
  )
  return CHANGELOG_KINDS.flatMap(kind =>
    (byKind[kind] ?? []).map(raw => ({ kind, ...readLine(raw, side) })),
  )
}

/** The entries of the menu, `{ id, topics }`: a topic each, the smallest ones together. */
export function topicEntries(lines, side) {
  const size = id => lines.filter(line => line.topic === id).length
  const present = TOPIC_ORDER[side].filter(size)
  const small = present.filter(id => size(id) < TOPIC_MIN_LINES)
  const entries = ids => ids.map(id => ({ id, topics: [id] }))
  if (small.length < 2) return entries(present)
  const large = present.filter(id => !small.includes(id))
  return [...entries(large), { id: TOPIC_OTHERS, topics: small }]
}

/** The lines of one page together, the page with the most lines first. */
export function byPage(lines) {
  const pages = new Map()
  for (const line of lines) pages.set(line.page, [...(pages.get(line.page) ?? []), line])
  return [...pages.values()].sort((a, b) => b.length - a.length).flat()
}

/** Cuts « the `NAME` setting » into pieces, to set apart what is written as code. */
export const inPieces = text =>
  text
    .split(/`([^`]+)`/)
    .map((words, n) => ({ words, code: n % 2 === 1 }))
    .filter(piece => piece.words)

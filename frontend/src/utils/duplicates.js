/* Pure helpers for the Duplicates screen — scoring, formatting and the
   rule-matching engine. Kept free of reactive state so they stay trivially
   testable; the reactive orchestration lives in composables/useDuplicates.js. */
import { formatBytes } from '@/utils/bytes'
import { localizedDate } from '@/utils/datetime'
import { formatLanguage } from '@/utils/formatIntlLabel'

// The key a title is ignored under: ``copies`` counts the files the media
// server names, those out of sight included, so that it does not move with them.
export function doubKey(item) {
  return `${item.id}_${item.copies ?? item.sources.length}`
}

// The files of a title sorted by programme: only those of one set are copies of
// each other (``differs_by``: another episode, another length).
export function copySets(item) {
  const sets = new Map()
  for (const src of item.sources) {
    const version = src.version ?? 0
    sets.set(version, [...(sets.get(version) || []), src])
  }
  return [...sets.values()]
}

// The fewest lines of each definition, the sharpest first: a few are lost when a film is encoded.
const LINES = { '8K': 4200, '5K': 2800, '4K': 2100, '1440p': 1400, '1080p': 1000, '720p': 700 }

const lettersOf = text => (text || '').toUpperCase().replace(/[^A-Z\d]/g, '')
const firstSaid = (names, text) => names.find(([said]) => said.test(lettersOf(text)))?.[1]

// One name for each codec, as typed in a rule or told by the media server: "265", "x265 10bit", "hvc1".
const CODECS = [
  [/HEVC|HVC1|HEV1|265/, 'HEVC'],
  [/AVC|264/, 'AVC'],
  [/AV1/, 'AV1'],
]
const codecOf = text => firstSaid(CODECS, text) ?? lettersOf(text)

// A definition as people type it: "4k", "Ultra HD", "2160p", "Full HD", "1080". "2K" is 1080 lines
// in a cinema and 1440 on a screen: the higher, never to keep less than was meant.
const TYPED = [
  [/8K|4320/, '8K'],
  [/5K|2880/, '5K'],
  [/4K|U(LTRA)?HD|2160/, '4K'],
  [/1440|2K|Q(UAD)?HD/, '1440p'],
  [/1080|F(ULL)?HD/, '1080p'],
  // Alone: "HDR" tells of the colours, "HDTV" of where the file comes from.
  [/720|^HD(READY)?$/, '720p'],
]
const linesAsked = text => LINES[firstSaid(TYPED, text)]

const linesOf = src => src.height || 0
const sizeOf = src => src.size_bytes || 0
const definitionOf = src => Object.values(LINES).find(lines => linesOf(src) >= lines) ?? 0

export function srcScore(src) {
  let s = 0
  const h = linesOf(src)
  if (h >= LINES['4K']) s += 40
  else if (h >= LINES['1080p']) s += 30
  else if (h >= LINES['720p']) s += 20
  else s += 5
  const codec = codecOf(src.codec)
  if (codec.includes('HEVC')) s += 25
  else if (codec.includes('AV1')) s += 30
  else if (codec.includes('AVC')) s += 15
  else s += 5
  const mb = sizeOf(src) / 1048576
  if (mb > 5000) s += 15
  else if (mb > 2000) s += 12
  else if (mb > 500) s += 8
  else s += 3
  const br = (src.bitrate || 0) / 1000000
  if (br > 20) s += 10
  else if (br > 10) s += 7
  else if (br > 5) s += 5
  else s += 2
  return s
}

// Two copies of one score are still told apart, never by their place in the list.
const byMerit = (a, b) =>
  srcScore(b) - srcScore(a) ||
  linesOf(b) - linesOf(a) ||
  sizeOf(b) - sizeOf(a) ||
  (b.bitrate || 0) - (a.bitrate || 0) ||
  (a.path < b.path ? -1 : 1)

export function bestSource(item) {
  if (!item.sources || item.sources.length < 2) return null
  return [...item.sources].sort(byMerit)[0]
}

export function isBest(item, src) {
  const b = bestSource(item)
  return b && b.path === src.path
}

export function scoreColor(s) {
  return s >= 70 ? 'var(--color-success)' : s >= 50 ? 'var(--color-warning)' : 'var(--color-error)'
}

export function fmtDate(d) {
  if (!d) return ''
  return localizedDate(new Date(d), {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
  })
}

// What the server writes for a track that names no language.
const UNKNOWN_LANGUAGE = 'und'

export const languageNames = (codes, locale, unknown) =>
  codes.map(code => (code === UNKNOWN_LANGUAGE ? unknown : formatLanguage(code, locale)))

// The languages heard in these copies, and nowhere in those that stay.
export function languagesLost(leaving, staying) {
  const left = new Set(staying.flatMap(src => src.audio))
  return [...new Set(leaving.flatMap(src => src.audio))].filter(language => !left.has(language))
}

const withMost = (sources, of) => {
  const most = Math.max(...sources.map(of))
  return sources.filter(src => of(src) === most)
}
// What each rule keeps among copies, nothing when it has no say about them.
const RULES = {
  keep_largest: sources => withMost(sources, sizeOf),
  keep_smallest: sources => withMost(sources.filter(sizeOf), src => -sizeOf(src)),
  // "At least": the next rule decides between those that reach it. When none does, or what was typed
  // is no definition, the sharpest stays.
  resolution: (sources, value) => {
    const enough = sources.filter(src => linesOf(src) >= linesAsked(value))
    return enough.length ? enough : withMost(sources, definitionOf)
  },
  codec: (sources, value) => sources.filter(src => codecOf(src.codec).includes(codecOf(value))),
}
const NEEDS_VALUE = new Set(['resolution', 'codec'])

// Each rule chooses among what the one before left, then the best of them wins: the sharpest first
// for whoever asks for a definition, a lower one never wins on its codec.
function chosen(sources, rules) {
  let left = sources
  for (const { field, value } of rules) {
    if (NEEDS_VALUE.has(field) && !value) continue
    const kept = RULES[field]?.(left, value) ?? []
    if (kept.length) left = kept
  }
  if (rules.some(({ field, value }) => field === 'resolution' && value))
    left = withMost(left, definitionOf)
  return [...left].sort(byMerit)[0]
}

// The copies to let go: one is chosen to stay, then any that alone speaks a language.
function leaving(sources, rules) {
  const staying = []
  const gone = []
  let left = sources
  while (left.length) {
    const next = chosen(left, rules)
    left = left.filter(src => src !== next)
    const isLast = !staying.length || languagesLost([next], staying).length
    ;(isLast ? staying : gone).push(next)
  }
  return gone
}

export function reclaimableBytes(item) {
  return copySets(item)
    .flatMap(sources => leaving(sources, []))
    .reduce((sum, src) => sum + sizeOf(src), 0)
}

export const reclaimableFor = item => formatBytes(reclaimableBytes(item))

// The end of each path, from its folder on, and long enough to tell them apart: two libraries
// often hold the same folder and the same name.
export function tellApart(paths) {
  const parts = paths.map(path => path.split(/[\\/]/))
  const longest = Math.max(...parts.map(names => names.length))
  for (let n = 2; n < longest; n++) {
    const ends = parts.map(names => names.slice(-n).join('/'))
    if (new Set(ends).size === ends.length) return ends
  }
  return paths
}

export function formatDuration(seconds) {
  const minutes = Math.round(seconds / 60)
  return minutes < 60
    ? `${minutes} min`
    : `${Math.floor(minutes / 60)} h ${String(minutes % 60).padStart(2, '0')}`
}

// Sources to delete for one item given the ordered rule list.
export function getDeleteTargets(item, rules) {
  return item.sources.length < 2 || !rules.length ? [] : leaving(item.sources, rules)
}

// What the rules delete for one title, each file with the copies kept for it. A
// file that also belongs to another title stays: that one may be keeping it.
export function getRuleDeletions(item, rules) {
  return copySets(item).flatMap(sources => {
    const doomed = getDeleteTargets({ sources }, rules)
    const kept = sources.filter(s => !doomed.includes(s))
    return doomed.filter(src => !src.shared).map(src => ({ item, src, kept }))
  })
}

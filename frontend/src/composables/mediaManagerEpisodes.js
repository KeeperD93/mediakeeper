/** Which episode a file is, when its name does not say it as "S01E10". */
import { EPISODE_WORDS } from '@/constants/tmdbLangs'
import { detectSeasonNum, numbersInName } from './mediaManagerHelpers'

// "Episode 10", "Ep. 07", "E10".
const ANNOUNCED = new RegExp(
  `(?<!\\p{L})(?:(?:${EPISODE_WORDS})[\\s._-]*|e)(\\d{1,4})(?!\\d)`,
  'iu',
)
// "ShowE05": the capital tells it from the name.
const GLUED = /(?<=\p{Ll})E(\d{1,4})(?!\d)/u

/** What a name announces: its episode, and its season unless it is silent about it. */
export function episodeOf(name) {
  const both = numbersInName(name)
  if (!name || both.season !== null) return both
  // Some systems write "é" as two characters. "[E9F01234]" is a checksum.
  const text = name.normalize('NFC').replace(/\[[\dA-F]{8}\]/i, ' ')
  const found = text.match(ANNOUNCED) ?? text.match(GLUED)
  return found ? { season: detectSeasonNum(text), episode: +found[1] } : both
}

// Where a bare number can be the episode: "05 - Title", "Show - 05", "Show 05".
const PLACES = [
  /^()(\d{1,4})(?=\s*-\s|\.\s|$)/,
  /^(.*?\s-\s)(\d{1,4})(?=\s|$)/,
  /^(.*[\s_-])(\d{1,4})$/,
]

/**
 * The episode of each file of a selection, from a bare number, or null. It can as well belong to
 * the title: all of them must have one at the same place, after the same words, each a different
 * episode of the season. Alone, a file has no other to confirm it.
 */
export function bareEpisodes(names, isInSeason) {
  const bare = names.map(name =>
    name
      .replace(/\.[^.\s]+$/, '')
      .replace(/\[[^\]]*\]|\([^)]*\)/g, ' ')
      .trim(),
  )
  for (const place of PLACES) {
    const found = bare.map(name => name.match(place))
    if (!found.every(Boolean) || new Set(found.map(([, before]) => before)).size !== 1) continue
    const numbers = found.map(([, , number]) => +number)
    if (new Set(numbers).size === numbers.length && numbers.every(isInSeason)) return numbers
  }
  return null
}

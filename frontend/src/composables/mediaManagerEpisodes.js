/** Which series, season and episode a file is, when its name does not say it as "S01E10". */
import { EPISODE_WORDS } from '@/constants/tmdbLangs'
import { FILE_TYPE } from '@/constants/mediaManager'
import { cleanName, detectSeasonNum, numbersInName } from './mediaManagerHelpers'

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

/** The season the folder of a file is for, null when it does not say. */
export function seasonOfFolder(path) {
  const folder = path?.split('/').at(-2) ?? ''
  // A bare number can be the series: "24".
  return /^\d+$/.test(folder) ? null : detectSeasonNum(folder)
}

/** The folder that names the series, above those of its seasons: "Show (2005)/Season 01". */
export function titleFolder(sub) {
  const folders = sub.split('/')
  // At the root, a short number can be the series: "24".
  return folders.filter((name, i) => cleanName(name) && !(i && /^\d{1,2}$/.test(name))).at(-1)
}

/** The title a row names: none for "Season 2", nor for "05 - Pilot" in the folder of a season. */
export function titleOf({ name, path, type }) {
  const isBareEpisode =
    type === FILE_TYPE.FILE && seasonOfFolder(path) !== null && episodeOf(name).episode === null
  return isBareEpisode ? '' : cleanName(name)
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

/**
 * Completes the files that announce no episode with their bare number, season by season. Gives back
 * those alone in theirs: no other confirms them.
 */
export function readBareNumbers(told, names, isEpisode) {
  const alone = new Set()
  for (const season of new Set(told.map(one => one.season))) {
    const silent = told.flatMap((one, i) =>
      one.season === season && one.episode === null ? [i] : [],
    )
    const bare = bareEpisodes(
      silent.map(i => names[i]),
      number => isEpisode(season, number),
    )
    if (bare) silent.forEach((at, i) => (told[at].episode = bare[i]))
    if (silent.length === 1) alone.add(silent[0])
  }
  return alone
}

/**
 * The file each name is for: the one that bears its numbers, else the next one down the list, never
 * of another season. Once some were told by their numbers, a file that says its own takes no other.
 * ``known`` holds the numbers of the names that may not show them: a model can leave them out.
 */
export function filesFor(names, files, known = []) {
  const wanted = names.map((name, i) => {
    const shown = numbersInName(name)
    return shown.season === null && known[i] ? known[i] : shown
  })
  const seasons = [...new Set(wanted.map(one => one.season))].filter(n => n !== null)
  const only = seasons.length === 1 ? seasons[0] : null
  const told = files.map(({ name, path }) => {
    const { season, episode } = episodeOf(name)
    return { season: season ?? seasonOfFolder(path) ?? only, episode }
  })
  readBareNumbers(
    told,
    files.map(f => f.name),
    (season, number) => wanted.some(one => one.season === season && one.episode === number),
  )
  const left = new Set(files.keys())
  const take = fits => {
    const at = [...left].find(i => fits(told[i]))
    left.delete(at)
    return files[at]
  }
  const found = wanted.map(({ season, episode }) =>
    take(one => episode !== null && one.episode === episode && one.season === season),
  )
  const byNumbers = found.some(Boolean)
  const mayBe = (one, season) => [one.season, season].includes(null) || one.season === season
  return found.map(
    (file, i) =>
      file ?? take(one => mayBe(one, wanted[i].season) && !(byNumbers && one.episode !== null)),
  )
}

/**
 * The models, replacements and language the previous page of the media manager kept in each browser. Only the
 * language ever changed a name. They are now the same for every administrator: a browser gives its own once.
 */
import { USUAL_MODELS } from '@/constants/fileManager'
import { RULE_TYPE } from '@/constants/mediaManager'
import { TMDB_LANGS } from '@/constants/tmdbLangs'

const RULES = 'mk_custom_rules'
const PROFILES = 'mk_rename_profiles'
// Among the checks of names, which stay in the browser.
const CHECKS = 'mk_anomaly_rules'

const WORDS = {
  n: '{title}',
  y: '{year}',
  s00e00: 'S{season}E{episode}',
  sxe: '{season}x{episode}',
  subt: '{audio}',
  airdate: '{date}',
}

function read(key, fallback) {
  try {
    return JSON.parse(localStorage.getItem(key)) ?? fallback
  } catch {
    return fallback // blocked storage, or not what the page had written
  }
}

/** ``{n} - {s00e00} - {t}`` in the words of today, or ``null`` for a model the server would refuse. */
function modelOf(format, isSeries) {
  const model = String(format ?? '').replace(/\{(\w+)\}/g, (whole, word) =>
    word === 't' ? (isSeries ? '{name}' : '{title}') : (WORDS[word] ?? whole),
  )
  const tells = isSeries ? /\{(episode|date)\}/ : /\{title\}/
  return tells.test(model) && model.length <= 200 ? model : null
}

const languageOf = code => (TMDB_LANGS.some(one => one.code === code) ? code : '')

function ruleOf({ from, to = '', type, enabled }) {
  const isExpression = type === RULE_TYPE.REGEX
  return {
    find: from,
    // "$1" was the first group: the server writes it "\1".
    replace: isExpression ? to.replace(/\$(\d)/g, '\\$1') : to,
    is_expression: isExpression,
    is_on: enabled !== false,
  }
}

const USUAL = { language: '', ...USUAL_MODELS }

const sameSettings = (one, other) =>
  ['series', 'movie', 'language'].every(key => one[key] === other[key])

/** Those of ``found`` that are not in ``saved`` yet, each under a name of its own: "Mine", then "Mine (2)". */
function savedBeside(saved, found) {
  const all = [...saved]
  for (const one of found) {
    if (all.some(other => sameSettings(one, other))) continue
    let name = one.name
    for (let n = 2; all.some(other => other.name === name); n++)
      name = `${one.name.slice(0, 54)} (${n})`
    all.push({ ...one, name })
  }
  return all.slice(saved.length)
}

export const isSameRule = (one, other) =>
  ['is_expression', 'find', 'replace'].every(key => one[key] === other[key])

/**
 * What this browser adds to the settings shared by all; ``null`` when it has nothing to add. The first one gives them
 * as they are. Once anything was chosen, another one changes no name of anybody, and loses nothing: its language and
 * its models are saved under ``name``, and its replacements are turned off. ``said``: what became of each, for the message.
 */
export function givenByBrowser(shared, name) {
  const checks = read(CHECKS, {})
  const own = {
    language: languageOf(checks._tmdbLang),
    series: modelOf(checks._renameFormat?.tv, true),
    movie: modelOf(checks._renameFormat?.movie, false),
  }
  const chosen = Object.entries(own).filter(
    ([key, value]) => value && value !== shared[key] && value !== USUAL[key],
  )
  const isFirst =
    !shared.rules.length &&
    !shared.saved.length &&
    Object.keys(USUAL).every(key => shared[key] === USUAL[key])
  const given = isFirst ? Object.fromEntries(chosen) : {}
  const aside = isFirst ? {} : Object.fromEntries(chosen)

  const rules = read(RULES, [])
    .filter(rule => rule?.from && rule.from.length <= 120 && (rule.to ?? '').length <= 120)
    .map(ruleOf)
    .filter(one => !shared.rules.some(other => isSameRule(one, other)))
    .map(one => (isFirst ? one : { ...one, is_on: false }))
  if (rules.length) given.rules = [...shared.rules, ...rules].slice(0, 100)

  const mine = Object.keys(aside).length
    ? [{ name, series: shared.series, movie: shared.movie, language: shared.language, ...aside }]
    : []
  const found = read(PROFILES, [])
    .filter(Boolean)
    .map(({ name, config }) => ({
      name: String(name ?? '').slice(0, 60),
      series: modelOf(config?.tv, true),
      movie: modelOf(config?.movie, false),
      language: languageOf(config?.lang),
    }))
    .concat(mine)
    .filter(one => one.name && one.series && one.movie)
  const saved = savedBeside(shared.saved, found)
  if (saved.length) given.saved = [...shared.saved, ...saved].slice(0, 50)
  if (!Object.keys(given).length) return null
  const isForAll = isFirst && (chosen.length || rules.length)
  const said = [
    isForAll && 'forAll',
    !isFirst && rules.length && 'rulesOff',
    saved.length && 'kept',
  ]
  return { given, said: said.filter(Boolean) }
}

/** The checks of names as the browser keeps them: with what it has still to give, and nothing it gave already. */
export function checksToKeep(checks) {
  const { _renameFormat, _tmdbLang } = read(CHECKS, {})
  return JSON.stringify({ ...checks, _renameFormat, _tmdbLang })
}

/** Once given, or of no use: left there, they would come back the day the shared ones are emptied. */
export function forgetInBrowser() {
  const { _renameFormat, _tmdbLang, ...checks } = read(CHECKS, {})
  try {
    localStorage.removeItem(RULES)
    localStorage.removeItem(PROFILES)
    if (_renameFormat || _tmdbLang) localStorage.setItem(CHECKS, JSON.stringify(checks))
  } catch {
    /* silent: a blocked storage kept nothing */
  }
}

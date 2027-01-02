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

/** What this browser adds to the settings shared by all, which win; ``null`` when it has nothing to add. */
export function givenByBrowser(shared) {
  const checks = read(CHECKS, {})
  const given = {}
  const language = languageOf(checks._tmdbLang)
  if (language && !shared.language) given.language = language
  for (const [kind, format] of [
    ['series', checks._renameFormat?.tv],
    ['movie', checks._renameFormat?.movie],
  ]) {
    const model = modelOf(format, kind === 'series')
    const isChosen = shared[kind] !== USUAL_MODELS[kind]
    if (model && !isChosen && model !== shared[kind]) given[kind] = model
  }
  const rules = read(RULES, [])
    .filter(rule => rule?.from && rule.from.length <= 120 && (rule.to ?? '').length <= 120)
    .map(ruleOf)
  if (rules.length && !shared.rules.length) given.rules = rules.slice(0, 100)
  const names = new Set(shared.saved.map(one => one.name))
  const saved = read(PROFILES, [])
    .map(({ name, config }) => ({
      name: String(name ?? '').slice(0, 60),
      series: modelOf(config?.tv, true),
      movie: modelOf(config?.movie, false),
      language: languageOf(config?.lang),
    }))
    .filter(one => one.name && one.series && one.movie && !names.has(one.name))
  if (saved.length) given.saved = [...shared.saved, ...saved].slice(0, 50)
  return Object.keys(given).length ? given : null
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

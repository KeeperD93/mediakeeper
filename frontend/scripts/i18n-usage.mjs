/**
 * Finds the texts the interface asks for that the locales do not hold.
 *
 * Two passes over the source, tests and stories left out:
 *   - what `t`, `te` and <i18n-t keypath> receive. A key built from parts must
 *     match at least one text once its variable parts are replaced;
 *   - every other string that starts like a key, for those kept in a constant
 *     and translated elsewhere.
 */
import { UNKNOWN, readSourceFiles, readStrings } from './source-strings.mjs'

/** Names of server settings: they share their first word with a group of texts. */
const NOT_TEXTS = new Set([
  'donation.enabled',
  'donation.url',
  'donation.message',
  'donation.button_label',
])

const TRANSLATE = new Set(['t', 'te', '$t', '$te'])
const KEY_SHAPE = /^\w+(\.\w+)+$/

/** The keys of a file: those it translates, then those it only names. */
export function collectKeys(source, options) {
  const translated = new Set()
  const named = new Set()
  const addAll = (keys, target) => keys.forEach(key => target.add(key))
  readStrings(source, options, {
    onCall(name, [key], read) {
      if (TRANSLATE.has(name) && key) addAll(read(key), translated)
    },
    onAttribute: (name, keys) => addAll(keys, name === 'keypath' ? translated : named),
    onString: keys => addAll(keys, named),
  })
  return { translated, named }
}

/** `texts` lists the keys the locales hold. Returns what is missing among the keys of a file. */
export function createKeyFinder(texts) {
  const known = new Set(texts)
  const roots = new Set(texts.map(key => key.split('.')[0]))
  const groups = new Set(
    texts.flatMap(key => key.split('.').map((_, depth, parts) => parts.slice(0, depth).join('.'))),
  )

  const exists = key => {
    if (!key.includes(UNKNOWN)) return known.has(key)
    const parts = key.split(UNKNOWN).map(part => part.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'))
    const pattern = new RegExp(`^${parts.join('.+')}$`)
    return texts.some(text => pattern.test(text))
  }
  // Nothing to compare when the whole key comes from elsewhere.
  const isKnowable = key => key.replaceAll(UNKNOWN, '') !== ''
  // The name of a group is fine there: longer keys are built from it.
  const looksLikeKey = key =>
    KEY_SHAPE.test(key.replaceAll(UNKNOWN, 'x')) &&
    roots.has(key.split('.')[0]) &&
    !groups.has(key) &&
    !NOT_TEXTS.has(key)

  return ({ translated, named }) => {
    const candidates = [...[...translated].filter(isKnowable), ...[...named].filter(looksLikeKey)]
    const missing = new Set(candidates.filter(key => !exists(key)))
    return [...missing].map(key => key.replaceAll(UNKNOWN, '*')).sort()
  }
}

export async function findMissingTexts(sourceDir, texts) {
  const findMissing = createKeyFinder(texts)
  return (await readSourceFiles(sourceDir)).flatMap(({ name, source, isComponent }) =>
    findMissing(collectKeys(source, { isComponent })).map(key => `${name}: no text for "${key}"`),
  )
}

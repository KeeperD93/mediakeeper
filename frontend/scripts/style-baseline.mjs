/**
 * Lowers the count of frozen style problems to what is left of them.
 *
 * stylelint-suppressions.json tolerates what a file had before a rule existed: stylelint
 * reads it by itself and fails when a file goes above its count. It says nothing when the
 * file goes below, which would let the problems come back.
 *
 *   node scripts/style-baseline.mjs            # lower the counts
 *   node scripts/style-baseline.mjs FILE...    # refuse those files if theirs can go down (commit hook)
 */
import { existsSync, readFileSync, writeFileSync } from 'node:fs'
import path from 'node:path'
import process from 'node:process'
import { fileURLToPath, pathToFileURL } from 'node:url'
import stylelint from 'stylelint'

const FRONTEND = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const BASELINE = 'stylelint-suppressions.json'

// A fixed order keeps the entries of two branches apart when they are merged.
const sorted = table => Object.entries(table).sort(([a], [b]) => (a < b ? -1 : 1))

/** The smaller of the two counts, for each file and rule. */
function lowerBaseline(baseline, current) {
  const lowered = {}
  for (const [file, rules] of sorted(baseline)) {
    const left = sorted(rules).flatMap(([rule, { count }]) => {
      const found = current[file]?.[rule] ?? 0
      return found ? [[rule, { count: Math.min(count, found) }]] : []
    })
    if (left.length) lowered[file] = Object.fromEntries(left)
  }
  return lowered
}

/** One line for each count that can go down. */
function findStale(baseline, current) {
  return Object.entries(baseline).flatMap(([file, rules]) =>
    Object.entries(rules).flatMap(([rule, { count }]) => {
      const found = current[file]?.[rule] ?? 0
      return found < count ? [`${file} ${rule}: ${found} left, ${count} frozen`] : []
    }),
  )
}

/** Counts the problems of the files, frozen ones included. */
async function countProblems(files, root) {
  if (!files.length) return {}
  const { results } = await stylelint.lint({
    files,
    configFile: path.join(root, '.stylelintrc.json'),
    // It reads the frozen counts from its working folder: from this one, it finds none.
    cwd: path.join(root, 'src'),
  })
  const counts = {}
  for (const { source, warnings } of results) {
    const ofFile = (counts[path.relative(root, source).split(path.sep).join('/')] = {})
    for (const { rule } of warnings) ofFile[rule] = (ofFile[rule] ?? 0) + 1
  }
  return counts
}

/** Returns the exit code. */
export async function main(args, root = FRONTEND) {
  const baselinePath = path.join(root, BASELINE)
  const baseline = JSON.parse(readFileSync(baselinePath, 'utf8'))
  const staged = new Set(
    args.map(file => path.relative(root, path.resolve(file)).split(path.sep).join('/')),
  )
  const frozen = args.length
    ? Object.fromEntries(Object.entries(baseline).filter(([file]) => staged.has(file)))
    : baseline
  const files = Object.keys(frozen)
    .map(file => path.join(root, file))
    .filter(file => existsSync(file))
  const current = await countProblems(files, root)

  if (!args.length) {
    writeFileSync(baselinePath, `${JSON.stringify(lowerBaseline(baseline, current), null, 2)}\n`)
    console.log('[style-baseline] lowered to what is left.')
    return 0
  }
  const stale = findStale(frozen, current)
  if (!stale.length) return 0
  console.error('[style-baseline] FAIL - fewer problems than frozen: they could come back.')
  for (const line of stale) console.error(`  ${line}`)
  console.error(`  Run "npm run lint:baseline" from frontend/ and commit ${BASELINE}.`)
  return 1
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  process.exit(await main(process.argv.slice(2)))
}

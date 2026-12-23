/**
 * Refuses a code file above 500 lines.
 *
 * Files that were already longer are listed with their size in
 * file-size-baseline.json: they may shrink, never grow.
 *
 *   node frontend/scripts/check-file-sizes.mjs            # whole repository (CI)
 *   node frontend/scripts/check-file-sizes.mjs FILE...    # those files (commit hook)
 *   node frontend/scripts/check-file-sizes.mjs --update   # lower the baseline after a split
 */
import { execFileSync } from 'node:child_process'
import { existsSync, readFileSync, writeFileSync } from 'node:fs'
import path from 'node:path'
import process from 'node:process'
import { fileURLToPath, pathToFileURL } from 'node:url'

export const MAX_LINES = 500
const CODE_FILE = /\.(vue|js|mjs|cjs|ts|py|css)$/
// An applied migration can no longer be split.
const MIGRATIONS = 'backend/alembic/versions/'

const REPO_ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..')
const BASELINE = 'file-size-baseline.json'

export function isChecked(file) {
  return CODE_FILE.test(file) && !file.startsWith(MIGRATIONS)
}

export function countLines(source) {
  if (source === '') return 0
  const breaks = source.split('\n').length - 1
  return source.endsWith('\n') ? breaks : breaks + 1
}

/** `sizes` and `baseline` map a path to a number of lines. */
export function findTooLong(sizes, baseline) {
  return Object.entries(sizes)
    .filter(([file, lines]) => lines > Math.max(MAX_LINES, baseline[file] ?? 0))
    .map(([file, lines]) =>
      file in baseline
        ? `${file}: ${lines} lines, it had ${baseline[file]}. A file above ${MAX_LINES} lines may only shrink: split it.`
        : `${file}: ${lines} lines, ${MAX_LINES} at most. Split it.`,
    )
}

/** The entries of files that were split or removed: left there, they would let the file grow back. */
export function findStale(sizes, baseline) {
  return Object.keys(baseline).filter(file => !(sizes[file] > MAX_LINES))
}

export function lowerBaseline(sizes, baseline) {
  return Object.fromEntries(
    Object.entries(baseline)
      .filter(([file]) => sizes[file] > MAX_LINES)
      .map(([file, lines]) => [file, Math.min(lines, sizes[file])]),
  )
}

function listRepositoryFiles(root) {
  const output = execFileSync(
    'git',
    ['ls-files', '-z', '--cached', '--others', '--exclude-standard'],
    { cwd: root, encoding: 'utf8', maxBuffer: 64 * 1024 * 1024 },
  )
  return output.split('\0').filter(Boolean)
}

function toRepositoryPath(file, root) {
  return path.relative(root, path.resolve(file)).split(path.sep).join('/')
}

function measure(files, root) {
  const sizes = {}
  for (const file of files.filter(isChecked)) {
    const fullPath = path.join(root, file)
    // Git still lists a file deleted from the working copy.
    if (existsSync(fullPath)) sizes[file] = countLines(readFileSync(fullPath, 'utf8'))
  }
  return sizes
}

/** Returns the exit code. */
export function main(args, root = REPO_ROOT) {
  const baselinePath = path.join(root, BASELINE)
  const baseline = JSON.parse(readFileSync(baselinePath, 'utf8'))
  const wholeRepository = args.length === 0 || args[0] === '--update'
  const files = wholeRepository
    ? listRepositoryFiles(root)
    : args.map(file => toRepositoryPath(file, root))
  const sizes = measure(files, root)

  const failures = findTooLong(sizes, baseline)
  if (args[0] === '--update') {
    const lowered = lowerBaseline(sizes, baseline)
    writeFileSync(baselinePath, `${JSON.stringify(lowered, null, 2)}\n`)
    console.log(`[file-sizes] baseline lowered: ${Object.keys(lowered).length} files.`)
  } else if (wholeRepository) {
    for (const file of findStale(sizes, baseline)) {
      failures.push(
        `${file}: no longer above ${MAX_LINES} lines. Drop it from the baseline with --update.`,
      )
    }
  }

  if (failures.length) {
    console.error('[file-sizes] FAIL')
    for (const failure of failures) console.error(`  ${failure}`)
    return 1
  }
  console.log(`[file-sizes] OK - ${Object.keys(sizes).length} files checked.`)
  return 0
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  process.exit(main(process.argv.slice(2)))
}

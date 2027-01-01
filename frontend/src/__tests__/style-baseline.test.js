import { spawnSync } from 'node:child_process'
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import path from 'node:path'
import process from 'node:process'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { main } from '../../scripts/style-baseline.mjs'

const STYLELINT = path.resolve('node_modules/stylelint/bin/stylelint.mjs')
const RULE = 'color-no-invalid-hex'
const FILE = 'src/assets/example.css'
// Four runs of the tool, each a process of its own: on a busy machine they outlast the five
// seconds a test is given.
const FOUR_RUNS = { timeout: 30_000 }

let root

function write(file, problems) {
  mkdirSync(path.dirname(path.join(root, file)), { recursive: true })
  writeFileSync(path.join(root, file), 'a { color: #ggg; }\n'.repeat(problems))
}

const baselinePath = () => path.join(root, 'stylelint-suppressions.json')

function freeze(counts) {
  const table = Object.entries(counts).map(([file, count]) => [file, { [RULE]: { count } }])
  writeFileSync(baselinePath(), JSON.stringify(Object.fromEntries(table)))
}

function frozen() {
  const table = Object.entries(JSON.parse(readFileSync(baselinePath(), 'utf8')))
  return Object.fromEntries(table.map(([file, rules]) => [file, rules[RULE].count]))
}

/** The answer of "npm run stylelint", which applies the counts by itself. */
const lint = () => spawnSync(process.execPath, [STYLELINT, 'src/**/*.css'], { cwd: root }).status

const check = (...files) =>
  main(
    files.map(file => path.join(root, file)),
    root,
  )

beforeEach(() => {
  root = mkdtempSync(path.join(tmpdir(), 'style-baseline-'))
  writeFileSync(path.join(root, '.stylelintrc.json'), JSON.stringify({ rules: { [RULE]: true } }))
  vi.spyOn(console, 'log').mockImplementation(() => {})
  vi.spyOn(console, 'error').mockImplementation(() => {})
})

afterEach(() => {
  vi.restoreAllMocks()
  rmSync(root, { recursive: true, force: true })
})

it('tolerates the frozen problems of a file, not one more, and none elsewhere', FOUR_RUNS, () => {
  freeze({ [FILE]: 2 })
  write(FILE, 2)
  expect(lint()).toBe(0)
  write(FILE, 3)
  expect(lint()).toBe(2)
  write(FILE, 1)
  expect(lint()).toBe(0)
  write('src/new.css', 1)
  expect(lint()).toBe(2)
})

it('only ever goes down', async () => {
  freeze({ 'src/grown.css': 1, [FILE]: 3, 'src/clean.css': 2, 'src/gone.css': 2 })
  write(FILE, 1)
  write('src/grown.css', 2)
  write('src/clean.css', 0)
  write('src/new.css', 5)
  expect(await main([], root)).toBe(0)
  expect(Object.entries(frozen())).toEqual([
    [FILE, 1],
    ['src/grown.css', 1],
  ])
})

it('stops a commit that leaves a count above what is left', async () => {
  freeze({ [FILE]: 3, 'src/other.css': 3 })
  write(FILE, 1)
  write('src/other.css', 3)
  write('src/new.css', 1)
  expect(await check('src/other.css', 'src/new.css')).toBe(0)
  expect(await check(FILE)).toBe(1)
  expect(console.error).toHaveBeenCalledWith(
    expect.stringContaining(`${FILE} ${RULE}: 1 left, 3 frozen`),
  )
  await main([], root)
  expect(await check(FILE)).toBe(0)
})

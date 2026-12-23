import { execFileSync } from 'node:child_process'
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import path from 'node:path'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
  MAX_LINES,
  countLines,
  findStale,
  findTooLong,
  isChecked,
  lowerBaseline,
  main,
} from '../../scripts/check-file-sizes.mjs'

const OLD = 'frontend/src/assets/old.css'

describe('isChecked', () => {
  it('covers code, tests included', () => {
    expect(isChecked('frontend/src/views/Test.vue')).toBe(true)
    expect(isChecked('backend/tests/test_example.py')).toBe(true)
    expect(isChecked(OLD)).toBe(true)
  })

  it('leaves out migrations and files that are not code', () => {
    expect(isChecked('backend/alembic/versions/001_example.py')).toBe(false)
    expect(isChecked('frontend/src/locales/fr.json')).toBe(false)
    expect(isChecked('README.md')).toBe(false)
  })
})

describe('countLines', () => {
  it('counts the last line with or without its line break', () => {
    expect(countLines('')).toBe(0)
    expect(countLines('a\nb\n')).toBe(2)
    expect(countLines('a\r\nb')).toBe(2)
  })
})

describe('findTooLong', () => {
  it('accepts a file at the limit and refuses one line more', () => {
    expect(findTooLong({ 'a.py': MAX_LINES }, {})).toEqual([])
    expect(findTooLong({ 'a.py': MAX_LINES + 1 }, {})).toHaveLength(1)
  })

  it('lets an old file keep its size or shrink, never grow', () => {
    expect(findTooLong({ [OLD]: 900 }, { [OLD]: 900 })).toEqual([])
    expect(findTooLong({ [OLD]: 700 }, { [OLD]: 900 })).toEqual([])
    expect(findTooLong({ [OLD]: 901 }, { [OLD]: 900 })[0]).toContain('it had 900')
  })
})

describe('the baseline', () => {
  it('reports the entries of split and removed files', () => {
    const baseline = { [OLD]: 900, 'gone.py': 600, 'split.py': 700 }
    expect(findStale({ [OLD]: 900, 'split.py': 200 }, baseline)).toEqual(['gone.py', 'split.py'])
  })

  it('only ever goes down', () => {
    const baseline = { [OLD]: 900, 'grown.py': 600, 'split.py': 700 }
    const sizes = { [OLD]: 800, 'grown.py': 650, 'split.py': 200, 'new.py': 999 }
    expect(lowerBaseline(sizes, baseline)).toEqual({ [OLD]: 800, 'grown.py': 600 })
  })
})

describe('the command', () => {
  let root
  const write = (file, lines) => {
    mkdirSync(path.dirname(path.join(root, file)), { recursive: true })
    writeFileSync(path.join(root, file), 'x\n'.repeat(lines))
  }
  const setBaseline = table =>
    writeFileSync(path.join(root, 'file-size-baseline.json'), JSON.stringify(table))

  beforeEach(() => {
    root = mkdtempSync(path.join(tmpdir(), 'file-sizes-'))
    execFileSync('git', ['init', '--quiet'], { cwd: root })
    setBaseline({})
    vi.spyOn(console, 'log').mockImplementation(() => {})
    vi.spyOn(console, 'error').mockImplementation(() => {})
  })

  afterEach(() => {
    vi.restoreAllMocks()
    rmSync(root, { recursive: true, force: true })
  })

  it('fails on a long file, wherever it is, and names it', () => {
    write('backend/services/example.py', MAX_LINES)
    expect(main([], root)).toBe(0)

    write('backend/services/example.py', MAX_LINES + 1)
    expect(main([], root)).toBe(1)
    expect(console.error).toHaveBeenCalledWith(
      expect.stringContaining('backend/services/example.py: 501 lines'),
    )
  })

  it('checks only the files it is given', () => {
    write('backend/long.py', 600)
    write('backend/short.py', 10)
    expect(main([path.join(root, 'backend/short.py')], root)).toBe(0)
    expect(main([path.join(root, 'backend/long.py')], root)).toBe(1)
  })

  it('asks for the entry of a split file to go, and --update removes it', () => {
    write(OLD, 300)
    setBaseline({ [OLD]: 900 })
    expect(main([], root)).toBe(1)
    expect(main(['--update'], root)).toBe(0)
    expect(JSON.parse(readFileSync(path.join(root, 'file-size-baseline.json'), 'utf8'))).toEqual({})
    expect(main([], root)).toBe(0)
  })

  it('does not let --update accept a file that grew', () => {
    write(OLD, 901)
    setBaseline({ [OLD]: 900 })
    expect(main(['--update'], root)).toBe(1)
    expect(main([], root)).toBe(1)
  })
})

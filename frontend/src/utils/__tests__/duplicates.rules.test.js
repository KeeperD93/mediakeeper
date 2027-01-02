// The rules choose the files to delete: copies and rules drawn at random (always the same draw),
// compared with what each rule promises, written here in the plainest way.
import { describe, expect, it } from 'vitest'
import { getDeleteTargets, srcScore } from '@/utils/duplicates'

const CODECS = { hevc: 'HEVC', HEVC: 'HEVC', x265: 'HEVC', h264: 'H264', AVC: 'H264', av1: 'AV1' }
const FLOOR = { '8K': 4200, '4K': 2100, '1440p': 1400, '1080p': 1000, '720p': 700 }
let seed = 7
const pick = list => list[(seed = (seed * 48271) % 2147483647) % list.length]

const copy = (i, audio = ['eng']) => ({
  path: `/media/${i}.mkv`,
  height: pick([4320, 2160, 1440, 1080, 1072, 720, 480]),
  codec: pick(Object.keys(CODECS)),
  size_bytes: pick([1e9, 3e9, 6e9, 9e9]),
  bitrate: pick([2e6, 8e6, 25e6]),
  audio,
})
const spokenCopy = i => copy(i, pick([['eng'], ['fre'], ['eng', 'fre'], ['jpn', 'eng'], ['und']]))
const rule = () =>
  pick([
    { field: 'keep_largest' },
    { field: 'keep_smallest' },
    ...Object.keys(FLOOR).map(value => ({ field: 'resolution', value })),
    ...['HEVC', 'H264', 'AV1'].map(value => ({ field: 'codec', value })),
  ])

// 1072 lines and 1080 are the same "1080p" on the page.
const definition = c => Object.values(FLOOR).find(lines => c.height >= lines) ?? 0
const withMost = (copies, of) => copies.filter(c => of(c) === Math.max(...copies.map(of)))
// The copies a rule may keep; none when it has nothing to say about this title.
const promised = (copies, { field, value }) => {
  if (field === 'keep_largest') return withMost(copies, c => c.size_bytes)
  if (field === 'keep_smallest') return withMost(copies, c => -c.size_bytes)
  if (field === 'codec') return copies.filter(c => CODECS[c.codec] === value)
  const enough = copies.filter(c => c.height >= FLOOR[value])
  // Too much to ask of this title: the sharpest it has.
  return enough.length ? enough : withMost(copies, definition)
}
// One rule after the other, on what is left: the best of the last ones may stay.
const mayStay = (copies, rules) => {
  const left = rules.reduce(
    (some, r) => (promised(some, r).length ? promised(some, r) : some),
    copies,
  )
  const asksForOne = rules.some(({ field }) => field === 'resolution')
  return withMost(asksForOne ? withMost(left, definition) : left, srcScore)
}
const keptOf = (sources, rules) => {
  const gone = getDeleteTargets({ sources }, rules)
  return sources.filter(c => !gone.includes(c))
}
const TITLES = Array.from({ length: 500 })

describe('the rules on any list of copies', () => {
  it('keeps one copy, the best of those every rule in turn agrees on', () => {
    for (const _ of TITLES) {
      const sources = [0, 1, 2].map(i => copy(i))
      const rules = [rule(), rule()]
      const kept = keptOf(sources, rules)

      const drawn = JSON.stringify({ rules, sources })
      expect(kept, drawn).toHaveLength(1)
      expect(mayStay(sources, rules), drawn).toContain(kept[0])
    }
  })

  it('never deletes the last copy to speak a language, and keeps no other for nothing', () => {
    let several = 0
    for (const _ of TITLES) {
      const sources = [0, 1, 2, 3].map(spokenCopy)
      const rules = [rule(), rule()]
      const kept = keptOf(sources, rules)
      if (kept.length > 1) several++

      const drawn = JSON.stringify({ rules, sources })
      const heard = new Set(kept.flatMap(c => c.audio))
      expect(
        sources.flatMap(c => c.audio).filter(language => !heard.has(language)),
        drawn,
      ).toEqual([])
      expect(
        mayStay(sources, rules).some(c => kept.includes(c)),
        drawn,
      ).toBe(true)
      // No more copies than languages: each one brought its own.
      expect(kept.length, drawn).toBeLessThanOrEqual(heard.size)
    }
    expect(several).toBeGreaterThan(0)
  })

  it('does not depend on the order of the list', () => {
    for (const _ of TITLES) {
      const sources = [0, 1, 2].map(spokenCopy)
      const rules = [rule()]
      const paths = list =>
        keptOf(list, rules)
          .map(c => c.path)
          .sort()
      expect(paths([...sources].reverse()), JSON.stringify({ rules, sources })).toEqual(
        paths(sources),
      )
    }
  })
})

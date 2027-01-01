// The rules choose the files to delete: copies and rules drawn at random (always the same draw),
// compared with what each rule promises, written here in the plainest way.
import { describe, expect, it } from 'vitest'
import { getDeleteTargets, srcScore } from '@/utils/duplicates'

const FLOOR = { '4K': 2100, '1080p': 1000, '720p': 700 }
let seed = 7
const pick = list => list[(seed = (seed * 48271) % 2147483647) % list.length]

const copy = i => ({
  path: `/media/${i}.mkv`,
  height: pick([2160, 1080, 1072, 720, 480]),
  codec: pick(['hevc', 'HEVC', 'h264', 'x265', 'av1']),
  size_bytes: pick([1e9, 3e9, 6e9, 9e9]),
  bitrate: pick([2e6, 8e6, 25e6]),
})
const rule = () =>
  pick([
    { field: 'keep_largest' },
    { field: 'keep_smallest' },
    ...Object.keys(FLOOR).map(value => ({ field: 'resolution', value })),
    ...['HEVC', 'H264', 'AV1'].map(value => ({ field: 'codec', value })),
  ])

const withMost = (copies, of) => copies.filter(c => of(c) === Math.max(...copies.map(of)))
// The copies a rule may keep; none when it has nothing to say about this title.
const promised = (copies, { field, value }) => {
  if (field === 'keep_largest') return withMost(copies, c => c.size_bytes)
  if (field === 'keep_smallest') return withMost(copies, c => -c.size_bytes)
  if (field === 'codec') return copies.filter(c => c.codec.toUpperCase().includes(value))
  return withMost(
    copies.filter(c => c.height >= FLOOR[value]),
    c => c.height,
  )
}

describe('the rules on any list of copies', () => {
  it('keeps one copy: of the first rule that has one, or else the best', () => {
    let settledByNone = 0
    for (let n = 0; n < 500; n++) {
      const sources = [0, 1, 2].map(copy)
      const rules = [rule(), rule()]
      const gone = getDeleteTargets({ sources }, rules)
      const kept = sources.filter(c => !gone.includes(c))
      const may = rules.map(r => promised(sources, r)).find(copies => copies.length)
      if (!may) settledByNone++

      const drawn = JSON.stringify({ rules, sources })
      expect(kept, drawn).toHaveLength(1)
      expect(may ?? withMost(sources, srcScore), drawn).toContain(kept[0])
    }
    expect(settledByNone).toBeGreaterThan(0)
  })
})

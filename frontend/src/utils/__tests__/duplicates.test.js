import { describe, expect, it } from 'vitest'
import {
  bestSource,
  doubKey,
  formatDuration,
  getDeleteTargets,
  getRuleDeletions,
  isBest,
  reclaimableFor,
  scoreColor,
  srcScore,
  tellApart,
} from '@/utils/duplicates'

const hi = { path: '/1', height: 2160, codec: 'HEVC', size_bytes: 8e9, bitrate: 25e6 }
const lo = { path: '/2', height: 1080, codec: 'H264', size_bytes: 4e9 }

describe('srcScore', () => {
  it('rewards higher resolution, modern codec, size and bitrate', () => {
    expect(srcScore(hi)).toBe(90) // 40 + 25 + 15 + 10
    expect(srcScore(lo)).toBe(59) // 30 + 15 + 12 + 2 (no bitrate)
  })
  it('floors an empty source to the minimum weights', () => {
    expect(srcScore({})).toBe(15) // 5 + 5 + 3 + 2
  })
})

describe('bestSource / isBest', () => {
  it('picks the highest-scoring source', () => {
    expect(bestSource({ sources: [lo, hi] })).toBe(hi)
  })
  it('returns null when there is less than two sources', () => {
    expect(bestSource({ sources: [hi] })).toBeNull()
    expect(bestSource({ sources: [] })).toBeNull()
  })
  it('matches the best source by path', () => {
    const item = { sources: [hi, lo] }
    expect(isBest(item, hi)).toBe(true)
    expect(isBest(item, lo)).toBe(false)
  })
})

describe('scoreColor', () => {
  it('maps score bands to theme tokens', () => {
    expect(scoreColor(70)).toBe('var(--color-success)')
    expect(scoreColor(50)).toBe('var(--color-warning)')
    expect(scoreColor(49)).toBe('var(--color-error)')
  })
})

describe('doubKey', () => {
  it('combines id and source count', () => {
    expect(doubKey({ id: 'm1', sources: [1, 2] })).toBe('m1_2')
    // A copy out of sight still counts, or an ignored title would come back.
    expect(doubKey({ id: 'm1', copies: 3, sources: [1, 2] })).toBe('m1_3')
  })
})

describe('reclaimableFor', () => {
  it('sums the non-best sources', () => {
    expect(reclaimableFor({ sources: [hi, lo] })).toBe('3.7 GB') // 4e9 wasted
  })
  it('returns zero for a single source', () => {
    expect(reclaimableFor({ sources: [hi] })).toBe('0 MB')
  })
})

describe('getDeleteTargets', () => {
  const item = { sources: [hi, lo] }
  it('keeps the largest / smallest on size rules', () => {
    expect(getDeleteTargets(item, [{ field: 'keep_largest' }])).toEqual([lo])
    expect(getDeleteTargets(item, [{ field: 'keep_smallest' }])).toEqual([hi])
  })
  it('takes a minimum resolution for a minimum: the next rule, or the best, decides above it', () => {
    const small = { ...lo, height: 720, path: '/4', size_bytes: 1e9 }
    const minimum = { field: 'resolution', value: '1080p' }
    const sources = [hi, lo, small]
    expect(getDeleteTargets({ sources }, [minimum])).toEqual([lo, small])
    expect(getDeleteTargets({ sources }, [minimum, { field: 'keep_smallest' }])).toEqual([
      hi,
      small,
    ])
  })
  it.each(['4K', '4k', 'UHD', '2160p', '1080p', '1080', 'FHD', '8K'])(
    'never lets the sharpest go for a better codec when asked for "%s"',
    value => {
      const old = { ...hi, codec: 'H264', size_bytes: 3e9, bitrate: 1e6 }
      const sources = [old, { ...lo, codec: 'AV1', size_bytes: 9e9, bitrate: 25e6 }]
      expect(getDeleteTargets({ sources }, [{ field: 'resolution', value }])).toEqual([sources[1]])
    },
  )
  it.each([
    ['1080', '/2'],
    ['FHD', '/2'],
    ['Full HD', '/2'],
    ['1 080p', '/2'],
    ['1440p', '/1'],
    ['HD', '/4'],
    ['HD Ready', '/4'],
    ['720', '/4'],
    ['4k', '/1'],
    ['UHD', '/1'],
    ['2160p', '/1'],
    ['Ultra HD', '/1'],
    ['4 K', '/1'],
    // Not understood: the sharpest, never the smallest of them all.
    ['SD', '/1'],
    ['best', '/1'],
    ['HDR', '/1'],
    ['HDR10+', '/1'],
    ['HDTV', '/1'],
  ])('"%s", then the smallest, keeps %s', (value, path) => {
    const sources = [hi, lo, { ...lo, height: 720, path: '/4', size_bytes: 1e9 }]
    const gone = getDeleteTargets({ sources }, [
      { field: 'resolution', value },
      { field: 'keep_smallest' },
    ])
    expect(sources.filter(src => !gone.includes(src)).map(src => src.path)).toEqual([path])
  })
  it.each(['4K', '1440p', '8K'])(
    'keeps the sharpest when none reaches "%s": the next rule does not choose a lesser one',
    value => {
      const small = { ...lo, height: 720, path: '/4', size_bytes: 1e9 }
      const rules = [{ field: 'resolution', value }, { field: 'keep_smallest' }]
      expect(getDeleteTargets({ sources: [lo, small] }, rules)).toEqual([small])
    },
  )
  it.each([
    ['8K', 4320],
    ['4320p', 4320],
    ['7680x4320', 4320],
    ['5K', 2880],
    ['4K', 2160],
    ['3840x2160', 2160],
    ['1440p', 1440],
    ['2560x1440', 1440],
    ['QHD', 1440],
    ['WQHD', 1440],
    ['Quad HD', 1440],
    // 1080 lines in a cinema, 1440 on a screen: never below what was meant.
    ['2K', 1440],
    ['1080i', 1080],
    ['HD', 720],
    // No name of these is known: the sharpest stays.
    ['576p', 4320],
    ['540p', 4320],
    ['480p', 4320],
    ['SD', 4320],
  ])('"%s", then the smallest, keeps the version of %i lines', (value, height) => {
    const sources = [4320, 2880, 2160, 1440, 1080, 720, 480].map(lines => ({
      path: `/${lines}`,
      height: lines,
      codec: 'HEVC',
      size_bytes: lines * 1e6,
    }))
    const rules = [{ field: 'resolution', value }, { field: 'keep_smallest' }]
    const gone = getDeleteTargets({ sources }, rules)
    expect(sources.filter(src => !gone.includes(src)).map(src => src.height)).toEqual([height])
  })
  it('keeps the sharpest of those that reach the minimum, whatever their codec', () => {
    const qhd = { ...lo, height: 1440, path: '/3' }
    const sources = [qhd, { ...lo, codec: 'HEVC' }]
    expect(getDeleteTargets({ sources }, [{ field: 'resolution', value: '1080p' }])).toEqual([
      sources[1],
    ])
  })
  it('keeps the matching codec', () => {
    expect(getDeleteTargets(item, [{ field: 'codec', value: 'H264' }])).toEqual([hi])
  })
  it('falls back to the best source when no rule resolves', () => {
    expect(getDeleteTargets(item, [{ field: 'codec', value: 'AV1' }])).toEqual([lo])
  })

  it.each(
    [
      ['H264', 'x264', 'h.264', 'AVC', ' avc '],
      ['264', 'avc1', 'H264/AVC', 'AVC (H.264)', 'x264 10bit'],
    ].flat(),
  )('knows the codec typed as "%s"', value => {
    expect(getDeleteTargets(item, [{ field: 'codec', value }])).toEqual([hi])
  })

  it.each(
    [
      ['H265', 'x265', 'hevc '],
      ['265', 'x265 10bit', 'HEVC 10 bits', 'H265/HEVC', 'hvc1', 'hev1'],
    ].flat(),
  )('knows the codec typed as "%s"', value => {
    const newer = { ...hi, codec: 'AV1', path: '/3' }
    expect(getDeleteTargets({ sources: [hi, newer] }, [{ field: 'codec', value }])).toEqual([newer])
  })
  it.each(['AV1', 'av1 ', 'AV1 10-bit'])('knows the codec typed as "%s"', value => {
    const newer = { ...lo, codec: 'AV1', path: '/3' }
    expect(getDeleteTargets({ sources: [hi, newer] }, [{ field: 'codec', value }])).toEqual([hi])
  })
  it.each([
    ['MPEG-4', 'MPEG4'],
    ['vc-1', 'VC1'],
    ['mpeg2', 'MPEG2VIDEO'],
  ])('still looks for "%s" in what the media server says', (value, codec) => {
    // Beside one the table does not know either.
    const [better, old] = [
      { ...hi, codec: 'VP9' },
      { ...lo, codec, path: '/3' },
    ]
    const gone = getDeleteTargets({ sources: [better, old] }, [{ field: 'codec', value }])
    expect(gone).toEqual([better])
  })
  it('returns nothing without rules or with a single source', () => {
    expect(getDeleteTargets(item, [])).toEqual([])
    expect(getDeleteTargets({ sources: [hi] }, [{ field: 'keep_largest' }])).toEqual([])
  })
})

describe('getRuleDeletions', () => {
  const rules = [{ field: 'keep_largest' }]
  const deletions = sources =>
    getRuleDeletions({ sources }, rules).map(({ src, kept }) => [src.path, kept.map(k => k.path)])

  it('compares only the files of one programme', () => {
    const double = { path: '/3', size_bytes: 9e9, version: 1 }
    const [big, small] = [hi, lo].map(s => ({ ...s, version: 0 }))
    expect(deletions([big, double, small])).toEqual([['/2', ['/1']]])
    expect(deletions([big, double])).toEqual([])
    // The space to win back follows the same line.
    expect(reclaimableFor({ sources: [big, double] })).toBe('0 MB')
  })

  it('leaves a file that another title also lists', () => {
    expect(deletions([hi, { ...lo, shared: true }])).toEqual([])
    // It may still be the one that stays.
    expect(deletions([{ ...hi, shared: true }, lo])).toEqual([['/2', ['/1']]])
  })
})

describe('labels', () => {
  it('names a file with its folder, and a length in hours', () => {
    expect(tellApart(['/media/Films/Test Movie/a.mkv', '/media/Films/Test Movie/b.mkv'])).toEqual([
      'Test Movie/a.mkv',
      'Test Movie/b.mkv',
    ])
    expect(tellApart(['D:\\Films\\a.mkv'])).toEqual(['Films/a.mkv'])
    // Two libraries with the same folder and the same name, then one folder inside another.
    expect(tellApart(['/media/Films/A/a.mkv', '/media/Films 4K/A/a.mkv'])).toEqual([
      'Films/A/a.mkv',
      'Films 4K/A/a.mkv',
    ])
    expect(tellApart(['/A/a.mkv', '/media/A/a.mkv'])).toEqual(['/A/a.mkv', 'media/A/a.mkv'])
    expect(formatDuration(1500)).toBe('25 min')
    expect(formatDuration(7500)).toBe('2 h 05')
  })
})

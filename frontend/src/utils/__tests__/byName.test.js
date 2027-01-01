import { describe, expect, it } from 'vitest'
import { byName } from '@/utils/byName'

describe('byName', () => {
  it.each([
    [
      ['Season 10', 'Season 2', 'Season 1'],
      ['Season 1', 'Season 2', 'Season 10'],
    ],
    [
      ['Test S01E10.mkv', 'Test S01E9.mkv', 'Test S01E02.mkv'],
      ['Test S01E02.mkv', 'Test S01E9.mkv', 'Test S01E10.mkv'],
    ],
    [
      ['b', 'Émile', 'a', 'Zoé'],
      ['a', 'b', 'Émile', 'Zoé'],
    ],
  ])('sorts %j as people count', (names, sorted) => {
    expect([...names].sort(byName)).toEqual(sorted)
  })
})

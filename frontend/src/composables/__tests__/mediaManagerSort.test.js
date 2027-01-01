// The order of the file list: the one a batch rename follows, episode after episode.
import { beforeEach, describe, expect, it } from 'vitest'
import { applyFilter, sortLeft } from '@/composables/mediaManagerNavigation'
import { files, filtered, sortMode } from '@/composables/mediaManagerState'

const entry = (name, type = 'folder') => ({ name, type, path: `/media/${name}` })
const shown = () => filtered.value.map(one => one.name)

beforeEach(() => {
  sortMode.value = 'name-asc'
  files.value = [
    ...['Season 1', 'Season 10', 'Season 2'].map(name => entry(name)),
    ...['Test E10.mkv', 'Test E9.mkv'].map(name => entry(name, 'file')),
  ]
})

describe('the file list by name', () => {
  it('puts Season 2 before Season 10, folders first', () => {
    applyFilter()
    expect(shown()).toEqual(['Season 1', 'Season 2', 'Season 10', 'Test E9.mkv', 'Test E10.mkv'])
  })

  it('does so from the end too', () => {
    sortLeft('name-desc')
    expect(shown()).toEqual(['Season 10', 'Season 2', 'Season 1', 'Test E10.mkv', 'Test E9.mkv'])
  })
})

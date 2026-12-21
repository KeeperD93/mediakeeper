/**
 * Bell wording for the library family: a season of a requested series, a
 * title of one of your lists, and an arrival in a genre you declared.
 *
 * What is checked is the choice of key and what is handed to it — one title
 * names itself, several only say how many, and the genre line picks its
 * plural form from the count.
 */
import { describe, it, expect, vi } from 'vitest'

import { labelForNotification } from '@/utils/portal/notificationLabel'

function label(type, payload) {
  const t = vi.fn(key => key)
  const text = labelForNotification({ type, payload }, t)
  return { text, calls: t.mock.calls }
}

describe('labelForNotification — library arrivals', () => {
  it('a season of a requested series names the season and the title', () => {
    const { calls } = label('request_season_available', { season: 2, title: 'Test Show' })

    expect(calls).toEqual([
      ['portal.notifications.tpl.requestSeasonAvailable', { season: 2, title: 'Test Show' }],
    ])
  })

  it('one title of a list names it', () => {
    const { calls } = label('list_item_available', { tmdb_id: 1, title: 'Test Movie' })

    expect(calls).toEqual([['portal.notifications.tpl.listItemAvailable', { title: 'Test Movie' }]])
  })

  it('several titles of a list only say how many', () => {
    const { calls } = label('list_item_available', { count: 4 })

    expect(calls).toEqual([['portal.notifications.tpl.listItemsAvailable', { n: '4' }]])
  })

  it('a genre arrival hands the count both to read and to pick the plural', () => {
    const { calls } = label('favorite_genre_added', { count: 3 })

    expect(calls).toEqual([['portal.notifications.tpl.favoriteGenreAdded', { n: '3' }, 3]])
  })

  it('a genre arrival that lost its count still reads as none', () => {
    const { calls } = label('favorite_genre_added', {})

    expect(calls).toEqual([['portal.notifications.tpl.favoriteGenreAdded', { n: '0' }, 0]])
  })
})

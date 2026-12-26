import { describe, expect, it } from 'vitest'
import { fullestHour, fullestMonth, groupHours, titlesOf } from '@/utils/portal/yearInReview'
import { recordsOf } from '@/utils/portal/yearRecords'

const line = (media_type, title, tmdb_id = null) => ({ media_type, title, tmdb_id })

describe('titlesOf', () => {
  it('names each title once, the favourites first, a film apart from the series of its name', () => {
    const months = [{ title: line('tv', 'Test') }, { title: null }, { title: line('movie', 'B') }]
    const review = { top_movies: [line('movie', 'Test')], top_series: [], months }

    expect(titlesOf(review).map(one => `${one.media_type} ${one.title}`)).toEqual([
      'movie Test',
      'tv Test',
      'movie B',
    ])
  })

  it('keeps two series of one name apart, and a title given two names together', () => {
    const top_series = [line('tv', 'Same Show', 1), line('tv', 'Same Show', 2)]
    const months = [{ title: line('tv', 'Renamed Show', 1) }]

    expect(titlesOf({ top_movies: [], top_series, months }).map(one => one.tmdb_id)).toEqual([1, 2])
  })
})

describe('fullestMonth', () => {
  it('is the longest one, the first of them when several are', () => {
    const months = [30, 90, 60, 90].map((minutes, i) => ({ month: i + 1, minutes }))
    expect(fullestMonth(months)).toEqual({ month: 2, minutes: 90 })
  })
})

describe('the hours of the week', () => {
  const week = [
    [0, 5, 7, 0],
    [0, 0, 7, 9],
  ]

  it('finds the fullest one', () => {
    expect(fullestHour(week)).toEqual({ day: 1, hour: 3, minutes: 9 })
    expect(fullestHour([[0, 0]])).toBeNull()
  })

  it('groups them without losing a minute', () => {
    expect(groupHours(week, 2)).toEqual([
      [5, 7],
      [0, 16],
    ])
    expect(groupHours(week, 1)).toEqual(week)
  })
})

describe('recordsOf', () => {
  const none = {
    longest_session: 0,
    streak: null,
    series_finished: null,
    year_before: null,
    rewatched: null,
    first_title: null,
    requests_served: 0,
    evenings_held: 0,
  }
  const told = (records, minutes = 600) =>
    recordsOf(
      { minutes, records: { ...none, ...records } },
      (key, more) => `${key.split('.').at(-1)}${more?.n ?? more?.year ?? ''}`,
      { time: String, day: String, counted: (key, n) => `${n} ${key}` },
    )

  it('has no line for what there was none of, nor for what nobody knows', () => {
    expect(told({})).toEqual([])
    expect(told({ series_finished: 0, evenings_held: 2 })).toEqual([
      { key: 'evenings', value: '2 evenings', label: 'eveningsHeld' },
    ])
  })

  it.each([
    [600, 500, 'percent+20', 'more2024'],
    [600, 800, 'percent-25', 'less2024'],
    [600, 601, 'percent0', 'same2024'],
  ])('compares %i minutes with %i the year before', (now, before, value, label) => {
    expect(told({ year_before: { year: 2024, minutes: before } }, now)).toEqual([
      { key: 'change', value, label },
    ])
  })
})

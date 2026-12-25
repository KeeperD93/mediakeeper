// A fictional member's years, and the profile page that leads to them.

import { jsonResponse } from './api-mocks.js'
import { portalSettingsHandlers } from './portal-auth-mocks.js'

const title = (media_type, name, minutes, tmdb_id = null) => ({
  title: name,
  media_type,
  tmdb_id,
  emby_item_id: null,
  // No image: a real one would need a server, and the layout does not depend on it.
  poster_url: null,
  minutes,
})
const trophy = (id, name_key, icon, rarity) => ({
  id,
  name_key: `portal.achievements.${name_key}`,
  icon,
  rarity,
})

export const YEAR = Object.freeze({
  years: [2026, 2025, 2024, 2023, 2022, 2021, 2020, 2019],
  year: 2026,
  in_progress: true,
  minutes: (12 * 24 + 4) * 60,
  movies: 148,
  episodes: 1312,
  busiest_month: { month: '2026-09', count: 142 },
  genres: [
    { id: 878, percentage: 34, count: 41 },
    { id: 35, percentage: 22, count: 27 },
    { id: 28, percentage: 18, count: 22 },
    { id: 18, percentage: 14, count: 17 },
    { id: 99, percentage: 6, count: 7 },
    { id: 27, percentage: 4, count: 5 },
  ],
  trophies: {
    count: 23,
    hardest: [
      trophy('movie_buff_5', 'movieBuff', 'Film', 'legendary'),
      trophy('serial_fan_4', 'serialFan', 'Tv', 'epic'),
      trophy('flight_time_3', 'flightTime', 'Timer', 'rare'),
      trophy('chatty_2', 'chatty', 'MessageCircle', 'uncommon'),
      trophy('collector_1', 'collector', 'Trophy', 'common'),
    ],
  },
  levels: { gained: 6, reached: 21 },
  top_movies: [
    title('movie', 'Test Movie', 486, 601),
    title(
      'movie',
      'Another Test Movie With a Name Far Too Long to Hold on One Line of a Phone',
      178,
      602,
    ),
    title('movie', 'Test Movie Gone From the Library', 121),
  ],
  top_series: [
    title('tv', 'Test Show', 5230, 501),
    title(
      'tv',
      'Another Test Show With a Name Far Too Long to Hold on One Line of a Phone',
      1240,
      502,
    ),
    title('tv', 'Short Show', 55, 503),
  ],
})

/** What My profile and the year in review ask for. */
export function yearHandlers({ review = YEAR, minutes = YEAR.minutes } = {}) {
  const at = (name, pathname, handler) => ({
    name,
    match: url => url.pathname === pathname,
    handler,
  })
  return [
    at('portal-year-in-review', '/api/portal/year-in-review', route => {
      const year = Number(new URL(route.request().url()).searchParams.get('year')) || review.year
      return jsonResponse({ ...review, year, in_progress: year === YEAR.year })(route)
    }),
    at(
      'portal-profile-full',
      '/api/portal/catalog/profile-full',
      jsonResponse({ stats: { total_plays: 1600, total_minutes: minutes, top_genres: [] } }),
    ),
    ...portalSettingsHandlers(),
  ]
}

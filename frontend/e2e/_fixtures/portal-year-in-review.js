// A fictional member's years, and the profile page that leads to them.

import { jsonResponse } from './api-mocks.js'
import { picture } from './pictures.js'
import { portalSettingsHandlers } from './portal-auth-mocks.js'

// A title with an id has a poster, drawn by `fromMediaServer` below; one gone from the library has neither.
const line = (media_type, name, tmdb_id = null) => ({
  title: name,
  media_type,
  tmdb_id,
  emby_item_id: tmdb_id && `e${tmdb_id}`,
  poster_url: tmdb_id && `/api/emby/image/e${tmdb_id}?type=Primary`,
})
const title = (media_type, name, minutes, seen, tmdb_id = null) => ({
  ...line(media_type, name, tmdb_id),
  minutes,
  seen,
})

/** A poster or a photo of its own colour, at the two heights the server has them drawn at. */
function fromMediaServer(route) {
  const { pathname, searchParams } = new URL(route.request().url())
  const large = searchParams.has('large')
  const [width, height] = pathname.includes('/user-image/')
    ? [large ? 400 : 80, large ? 400 : 80]
    : [large ? 600 : 200, large ? 900 : 300]
  const seed = Number(pathname.replace(/\D/g, ''))
  return route.fulfill({ contentType: 'image/png', body: picture(width, height, seed) })
}

// Somebody of the evenings and of the weekends, less in summer, never on a few days.
const DAYS = Array.from({ length: 365 }, (_, day) =>
  day % 11 === 3 ? 0 : 20 + ((day * 37) % 90) + (day % 7 > 4 ? 60 : 0) + (day === 225 ? 380 : 0),
)
const HOURS = Array.from({ length: 7 }, (_, day) =>
  Array.from({ length: 24 }, (_, hour) => {
    const fromTen = Math.min((hour + 2) % 24, (46 - hour) % 24)
    return Math.round((day > 4 ? 900 : 540) * Math.exp(-(fromTen ** 2) / 14))
  }),
)
const MONTHS = Array.from({ length: 12 }, (_, i) => ({
  month: i + 1,
  minutes: [21, 18, 26, 15, 12, 19, 30, 34, 46, 29, 22, 20][i] * 60,
  movies: 3 + i,
  episodes: 40 + i * 9,
  title: line(i % 3 ? 'tv' : 'movie', `Test Title ${i + 1}`, i === 5 ? null : 701 + i),
}))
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
  plays: 1460,
  movies: 148,
  episodes: 1312,
  days: DAYS,
  hours: HOURS,
  months: MONTHS,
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
  best_rank: { rank: 2, month: '2026-08' },
  viewer: 'night_owl',
  has_rival: true,
  roots: {
    decades: [2, 4, 5, 9, 22, 31, 38, 64, 100].map((titles, i) => ({
      decade: 1940 + i * 10,
      titles,
    })),
    languages: [
      ['en', 168],
      ['fr', 50],
      ['ja', 25],
      ['ko', 17],
      ['es', 11],
      ['da', 4],
    ].map(([language, titles]) => ({ language, titles })),
    oldest: { title: line('movie', 'Test Classic', 801), year: 1942 },
  },
  records: {
    longest_session: 460,
    streak: { days: 23, from: '2026-09-02', to: '2026-09-24' },
    series_finished: 11,
    year_before: { year: 2025, minutes: 14_860 },
    rewatched: { title: line('movie', 'Test Movie', 601), times: 4 },
    first_title: { title: line('movie', 'Test Movie Three', 603), day: '2026-01-01' },
    requests_served: 34,
    evenings_held: 9,
  },
  top_movies: [
    title('movie', 'Test Movie', 486, 4, 601),
    title(
      'movie',
      'Another Test Movie With a Name Far Too Long to Hold on One Line of a Phone',
      178,
      2,
      602,
    ),
    title('movie', 'Test Movie Gone From the Library', 121, 1),
  ],
  top_series: [
    title('tv', 'Test Show', 5230, 96, 501),
    title(
      'tv',
      'Another Test Show With a Name Far Too Long to Hold on One Line of a Phone',
      1240,
      24,
      502,
    ),
    title('tv', 'Short Show', 55, 0, 503),
  ],
})

/** Three movies, nothing known of them, and a server that has just begun to count. */
export const SHORT_YEAR = Object.freeze({
  ...YEAR,
  years: [2026],
  minutes: 351,
  plays: 3,
  movies: 3,
  episodes: 0,
  days: DAYS.map((_, day) => ([350, 357, 363].includes(day) ? 117 : 0)),
  hours: [],
  months: MONTHS.map(month =>
    month.month === 12
      ? { month: 12, minutes: 351, movies: 3, episodes: 0, title: line('movie', 'Test Movie', 601) }
      : { month: month.month, minutes: 0, movies: 0, episodes: 0, title: null },
  ),
  genres: [],
  trophies: { count: 0, hardest: [] },
  levels: null,
  best_rank: null,
  viewer: 'own_pace',
  has_rival: false,
  roots: { decades: [], languages: [], oldest: null },
  records: {
    longest_session: 117,
    streak: null,
    series_finished: null,
    year_before: null,
    rewatched: null,
    first_title: { title: line('movie', 'Test Movie', 601), day: '2026-12-17' },
    requests_served: 0,
    evenings_held: 0,
  },
  top_movies: [1, 2, 3].map(n => title('movie', `Test Movie ${n}`, 117, 1, 600 + n)),
  top_series: [],
})

export const RIVAL = Object.freeze({
  user_id: 7,
  display_name: 'Bob',
  avatar_url: '/api/emby/user-image/7',
  avatar_effect: 'ranking',
  tier: 'gold',
  months_apart: 9,
  months_together: 12,
  duel: { months_ahead: [7, 5], trophies: [23, 26], level: [21, 19] },
})

/** What My profile and the year in review ask for. The profile invites to the year until it was looked at. */
export function yearHandlers({ review = YEAR, minutes = YEAR.minutes, rival = RIVAL } = {}) {
  let invited = review.year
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
    at('portal-year-seen', '/api/portal/year-in-review/seen', route => {
      if (route.request().postDataJSON().year === invited) invited = null
      return jsonResponse({ success: true })(route)
    }),
    at(
      'portal-year-rival',
      '/api/portal/year-in-review/rival',
      rival ? jsonResponse(rival) : jsonResponse({ detail: 'rival_not_found' }, 404),
    ),
    {
      name: 'emby-pictures',
      match: url => /^\/api\/emby\/(user-)?image\//.test(url.pathname),
      handler: fromMediaServer,
    },
    at('portal-profile-full', '/api/portal/catalog/profile-full', route =>
      jsonResponse({
        stats: { total_plays: 1600, total_minutes: minutes, top_genres: [] },
        year_in_review: invited,
      })(route),
    ),
    ...portalSettingsHandlers(),
  ]
}

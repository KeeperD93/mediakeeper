/** Two fictional years for the unit tests: a full one, and one of three movies. */
import { reactive, ref } from 'vue'

const known = []
/** One number per title, as they have. */
const numberOf = title => {
  if (!known.includes(title)) known.push(title)
  return 101 + known.indexOf(title)
}
const line = (media_type, title, poster = true) => ({
  title,
  media_type,
  tmdb_id: numberOf(title),
  emby_item_id: title,
  poster_url: poster ? `/api/emby/image/${encodeURIComponent(title)}?type=Primary` : null,
})
const month = (number, more = {}) => ({
  month: number,
  minutes: 0,
  movies: 0,
  episodes: 0,
  title: null,
  ...more,
})

export const FULL = Object.freeze({
  years: [2025, 2024],
  year: 2025,
  in_progress: false,
  minutes: 17_520,
  plays: 1460,
  movies: 148,
  episodes: 1312,
  busiest_month: { month: '2025-09', count: 142 },
  days: Array.from({ length: 365 }, (_, day) => (day === 225 ? 460 : 45)),
  hours: Array.from({ length: 7 }, (_, day) =>
    Array.from({ length: 24 }, (_, hour) => (day === 5 && hour === 22 ? 900 : 10)),
  ),
  months: Array.from({ length: 12 }, (_, i) =>
    month(i + 1, {
      minutes: i === 8 ? 2760 : 1200,
      movies: 1,
      episodes: 40,
      title: line('tv', `Test Show ${i + 1}`),
    }),
  ),
  genres: [
    { id: 878, percentage: 60, count: 30 },
    { id: 35, percentage: 40, count: 20 },
  ],
  trophies: {
    count: 23,
    hardest: [
      {
        id: 'movie_buff_5',
        name_key: 'portal.achievements.movieBuff',
        icon: 'Film',
        rarity: 'legendary',
      },
    ],
  },
  levels: { gained: 6, reached: 21 },
  best_rank: { rank: 2, month: '2025-08' },
  viewer: 'night_owl',
  has_rival: true,
  roots: {
    decades: [
      { decade: 1940, titles: 1 },
      { decade: 2020, titles: 9 },
    ],
    languages: [
      { language: 'en', titles: 8 },
      { language: 'fr', titles: 2 },
    ],
    oldest: { title: line('movie', 'Test Classic'), year: 1942 },
  },
  records: {
    longest_session: 460,
    streak: { days: 23, from: '2025-09-02', to: '2025-09-24' },
    series_finished: 11,
    year_before: { year: 2024, minutes: 14_600 },
    rewatched: { title: line('movie', 'Test Movie'), times: 4 },
    first_title: { title: line('movie', 'Another Movie'), day: '2025-01-03' },
    requests_served: 1,
    evenings_held: 9,
  },
  top_movies: [
    { ...line('movie', 'Test Movie'), minutes: 486, seen: 4 },
    { ...line('movie', 'Third Movie', false), minutes: 90, seen: 0 },
  ],
  top_series: [{ ...line('tv', 'Test Show'), minutes: 5230, seen: 96 }],
})

export const SHORT = Object.freeze({
  ...FULL,
  minutes: 351,
  plays: 3,
  movies: 3,
  episodes: 0,
  hours: [],
  days: FULL.days.map((_, day) => (day === 350 ? 351 : 0)),
  months: FULL.months.map(({ month: number }) =>
    number === 12 ? month(12, { minutes: 351, title: line('movie', 'Test Movie') }) : month(number),
  ),
  genres: [],
  trophies: { count: 0, hardest: [] },
  levels: null,
  best_rank: null,
  viewer: 'own_pace',
  has_rival: false,
  roots: { decades: [{ decade: 2020, titles: 3 }], languages: [], oldest: null },
  records: {
    longest_session: 117,
    streak: null,
    series_finished: null,
    year_before: null,
    rewatched: null,
    first_title: null,
    requests_served: 0,
    evenings_held: 0,
  },
  top_series: [],
})

export const BOB = Object.freeze({
  user_id: 7,
  display_name: 'Bob',
  avatar_url: null,
  avatar_effect: null,
  tier: 'gold',
  months_apart: 9,
  months_together: 12,
  duel: { months_ahead: [7, 5], trophies: [0, 0], level: [21, 19] },
})

/** What the stage lends a scene mounted alone. */
export const lent = (more = {}) => ({
  calm: ref(true),
  burst: () => {},
  rival: reactive({ rival: null }),
  ...more,
})

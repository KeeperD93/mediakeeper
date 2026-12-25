/** The year in review: how it is looked at, and the scenes it is told in. */

/** `?view=…` of its address. Without one, the scenes. */
export const YEAR_VIEW = Object.freeze({ SUMMARY: 'summary' } as const)

/** In the order they are told. Each has its sky, `--portal-year-sky-<name>`. */
export const YEAR_SCENE = Object.freeze({
  OPENING: 'opening',
  DAYS: 'days',
  HOURS: 'hours',
  MONTHS: 'months',
  FAVORITES: 'favorites',
  RECORDS: 'records',
  RIVAL: 'rival',
  GENRES: 'genres',
  ROOTS: 'roots',
  TROPHIES: 'trophies',
  CARD: 'card',
} as const)

export type YearScene = (typeof YEAR_SCENE)[keyof typeof YEAR_SCENE]

/** What a scene takes when they play by themselves. */
export const YEAR_SCENE_MS = 6500

/** The media manager in its new version: which one is open, and how its list is shown. */
export const FILE_MANAGER_VERSION = Object.freeze({ CLASSIC: 'classic', NEW: 'new' } as const)

export type FileManagerVersion = (typeof FILE_MANAGER_VERSION)[keyof typeof FILE_MANAGER_VERSION]

/** What the list shows: one folder, several of them opened together, or every place at once. */
export const SCOPE = Object.freeze({ FOLDER: 'folder', TOGETHER: 'together', ALL: 'all' } as const)

export const SORT = Object.freeze({ NAME: 'name', SIZE: 'size', DATE: 'date' } as const)

/** A file dropped there since less than a day is marked as new. */
export const NEW_FILE_MS = 24 * 60 * 60 * 1000

/** Lines drawn at once: a folder can hold thousands of them. */
export const LINES_AT_ONCE = 150

/** Files named without being asked: beyond, or for every place at once, the page asks first. */
export const NAMED_AT_ONCE = 300

/** The names given when nobody chose: ``SERIES_MODEL`` and ``MOVIE_MODEL`` of the server. */
export const USUAL_MODELS = Object.freeze({
  series: '{title} - S{season}E{episode} - {name}',
  movie: '{title} ({year})',
} as const)

/** What the guided tour shows, in order: each is the ``data-tour`` of a part of the page. */
export const TOUR_STEPS = Object.freeze([
  'welcome',
  'places',
  'path',
  'bar',
  'names',
  'list',
  'actions',
  'duo',
  'history',
  'version',
] as const)

/** How the letters of every new name are written. */
export const NAME_CASE = Object.freeze({
  AS_IS: 'as_is',
  TITLE: 'title',
  UPPER: 'upper',
  LOWER: 'lower',
} as const)

/** What the page says of a new name. The last three are decided here, the others by the server. */
export const NAME_STATE = Object.freeze({
  SURE: 'sure',
  CHECK: 'check',
  UNKNOWN: 'unknown',
  WAITING: 'waiting',
  DONE: 'done',
  MINE: 'mine',
  KEPT: 'kept',
} as const)

/** Why a name is to be checked, or why there is none. ``MOVED`` is decided here. */
export const NAME_WHY = Object.freeze({
  TITLE_UNKNOWN: 'title_unknown',
  TITLE_UNSURE: 'title_unsure',
  TMDB_SILENT: 'tmdb_silent',
  SEASON_DIFFERS: 'season_differs',
  SEASON_GUESSED: 'season_guessed',
  BY_ORDER: 'by_order',
  NUMBER_ALONE: 'number_alone',
  COUNTED_ON: 'counted_on',
  NO_NUMBER: 'no_number',
  NOT_ON_TMDB: 'not_on_tmdb',
  SEASON_NOT_ON_TMDB: 'season_not_on_tmdb',
  OTHER_ORDER: 'other_order',
  NOT_A_TITLE: 'not_a_title',
  SEVERAL_TITLES: 'several_titles',
  ONE_SEASON: 'one_season',
  SAME_NAME: 'same_name',
  NAME_TAKEN: 'name_taken',
  NOTHING_LEFT: 'nothing_left',
  BONUS: 'bonus',
  MOVED: 'moved',
} as const)

/** What is done to files, as the server knows it. */
export const GESTURE = Object.freeze({
  RENAME: 'rename',
  MOVE: 'move',
  EXTRACT: 'extract',
  DELETE: 'delete',
  TRASH: 'trash',
  UNDO: 'undo',
} as const)

export const GESTURE_STATUS = Object.freeze({
  ASKED: 'asked',
  RUNNING: 'running',
  DONE: 'done',
  PARTIAL: 'partial',
  STOPPED: 'stopped',
  INTERRUPTED: 'interrupted',
} as const)

/** How a line of a gesture ends when nothing went wrong. */
export const LINE_OVER: readonly string[] = Object.freeze(['done', 'same'])
/** The gesture was stopped, or cut short, before this line. */
export const LINE_NOT_DONE = 'not_done'
/** Another file has this name there: the two can be compared. */
export const NAME_TAKEN_THERE = 'destination_exists'

/** The files of one gesture, at most. */
export const GESTURE_LINES_MAX = 2000

/** What a title is: new ones of each kind have a place of their own. */
export const KIND = Object.freeze({
  SERIES: 'series',
  SERIES_ANIME: 'series_anime',
  SERIES_ANIMATION: 'series_animation',
  SERIES_DOCUMENTARY: 'series_documentary',
  FILMS: 'films',
  FILMS_ANIME: 'films_anime',
  FILMS_ANIMATION: 'films_animation',
  FILMS_DOCUMENTARY: 'films_documentary',
} as const)

export type Kind = (typeof KIND)[keyof typeof KIND]

const TMDB_ANIMATION = 16
const TMDB_DOCUMENTARY = 99

/** The kind of a title, as TMDB describes it. */
export function kindOf(
  isSeries: boolean,
  { genre_ids: genres = [], language }: { genre_ids?: number[]; language?: string },
): Kind {
  const base = isSeries ? KIND.SERIES : KIND.FILMS
  if (genres.includes(TMDB_DOCUMENTARY)) return `${base}_documentary`
  if (!genres.includes(TMDB_ANIMATION)) return base
  return language === 'ja' ? `${base}_anime` : `${base}_animation`
}

/** What to do with files whose place has the same episode or film under another name. */
export const ALREADY = { LEAVE: 'leave', BOTH: 'both' } as const

/**
 * Polls, under the names and the limits the server holds them to.
 * `backend/tests/test_polls_parity.py` fails if the two sides drift apart.
 */
export const POLL_AUDIENCE = Object.freeze({
  EVERYONE: 'everyone',
  STAFF: 'staff',
  ADMINS: 'admins',
  MODERATORS: 'moderators',
} as const)

export type PollAudience = (typeof POLL_AUDIENCE)[keyof typeof POLL_AUDIENCE]

/** How long a poll may stay open, in hours. */
export const POLL_HOURS: readonly number[] = Object.freeze([12, 24, 168, 360, 720])

/** For how many days its result may show once it is over. */
export const POLL_RESULT_DAYS: readonly number[] = Object.freeze([1, 3, 7, 15, 30])

export const POLL_QUESTION_MAX = 200
export const POLL_DESCRIPTION_MAX = 1000
export const POLL_OPTION_MAX = 100
export const POLL_ANSWER_MAX = 500
export const POLL_MIN_OPTIONS = 2
export const POLL_MAX_OPTIONS = 10
export const POLL_MAX_OPEN = 3
/** Names or texts one page of answers holds. */
export const POLL_ANSWERS_PER_PAGE = 20

/** What the server says of an answer it refused, when a screen does more than word it. */
export const POLL_REFUSAL = Object.freeze({
  NOT_FOUND: 'poll_not_found',
  OVER: 'poll_over',
  CHANGED: 'poll_changed',
  ANSWERED_ELSEWHERE: 'poll_answered_elsewhere',
  TEXT_MISSING: 'poll_text_missing',
} as const)

/** How often an open screen reads the votes again. */
export const POLL_REFRESH_MS = 30_000

/** Below this many people asked, an anonymous vote hides little. */
export const POLL_FEW_PEOPLE = 3

/** The two halves of the news tab of the administration. */
export const ADMIN_NEWS_VIEW = Object.freeze({
  NEWS: 'news',
  POLLS: 'polls',
} as const)

export type AdminNewsView = (typeof ADMIN_NEWS_VIEW)[keyof typeof ADMIN_NEWS_VIEW]

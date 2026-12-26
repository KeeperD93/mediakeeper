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

/** Why the server refuses an answer: nothing was saved, and trying again as is will not help. */
export const POLL_REFUSAL = Object.freeze({
  NOT_FOUND: 'poll_not_found',
  OVER: 'poll_over',
  CHANGED: 'poll_changed',
  ANSWERED_ELSEWHERE: 'poll_answered_elsewhere',
  ANOTHER_ACCOUNT: 'poll_another_account',
  INVALID_CHOICE: 'poll_invalid_choice',
  INVALID_KEY: 'poll_invalid_key',
  TEXT_MISSING: 'poll_text_missing',
} as const)

/** How the sending of an answer went. UNKNOWN: nothing answers any more, not even to tell. */
export const POLL_OUTCOME = Object.freeze({
  SAVED: 'saved',
  REFUSED: 'refused',
  FAILED: 'failed',
  UNKNOWN: 'unknown',
} as const)

export type PollOutcome = (typeof POLL_OUTCOME)[keyof typeof POLL_OUTCOME]

/** Past this length, the answers of a poll stand one above the other. */
export const POLL_LONG_OPTION = 40

/** Nothing is sent this soon after the choices moved: the pause a double click may take. */
export const POLL_SETTLE_MS = 500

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

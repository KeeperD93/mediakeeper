/**
 * States of a title marked as adult by hand. Kept in sync with
 * backend/constants/adult_marks.py. Only `confirmed` hides anything.
 */
export const ADULT_MARK_STATUS = Object.freeze({
  PENDING: 'pending',
  CONFIRMED: 'confirmed',
  REJECTED: 'rejected',
} as const)

export type AdultMarkStatus = (typeof ADULT_MARK_STATUS)[keyof typeof ADULT_MARK_STATUS]

/** What the server answers to a report. Only an admin gets `confirmed`. */
export const ADULT_REPORT = Object.freeze({
  RECEIVED: 'received',
  ALREADY_REVIEWED: 'already_reviewed',
  CONFIRMED: 'confirmed',
} as const)

export type AdultReport = (typeof ADULT_REPORT)[keyof typeof ADULT_REPORT]

/** Refusals that mean the list on screen is out of date: it is loaded again. */
export const ADULT_MARK_STALE_CODES: readonly string[] = [
  'adult_mark_already_reviewed',
  'adult_mark_not_found',
]

/** Sub-tab id of the review screen in `/admin/portal` (`?tab=`), also opened from the bell. */
export const ADULT_MARKS_TAB = 'adultMarks'

/** Window event from the bell: a review screen already open shows what waits now. */
export const ADULT_MARKS_REVIEW_EVENT = 'mk-adult-marks-review'

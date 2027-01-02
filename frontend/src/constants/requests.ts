/**
 * Lifecycle statuses for portal media requests.
 *
 * `ACTIONABLE_REQUEST_STATUSES` lists the subset that admins can still act
 * on (approve / reject). Used by admin filters and notification badges.
 */
export const REQUEST_STATUS = Object.freeze({
  PENDING: 'pending',
  APPROVED: 'approved',
  REJECTED: 'rejected',
  AVAILABLE: 'available',
} as const)

export type RequestStatus = (typeof REQUEST_STATUS)[keyof typeof REQUEST_STATUS]

export const ACTIONABLE_REQUEST_STATUSES: readonly RequestStatus[] = [REQUEST_STATUS.PENDING]

/**
 * Codes the status endpoint answers (409) when an admin marks a request
 * available while Emby does not, or cannot be checked to, hold the title.
 * Resending with `force` confirms it anyway.
 */
export const REQUEST_LIBRARY_ERROR = Object.freeze({
  NOT_IN_LIBRARY: 'not_in_library',
  CHECK_FAILED: 'library_check_failed',
} as const)

export type RequestLibraryError = (typeof REQUEST_LIBRARY_ERROR)[keyof typeof REQUEST_LIBRARY_ERROR]

/** Answered (409) when somebody else decided on the request since the page showed it. */
export const REQUEST_ALREADY_DECIDED = 'already_decided'

/**
 * Max titles the backend accepts per batch-status call (mirrors
 * `BATCH_STATUS_MAX_IDS` in backend/api/portal/requests.py). The frontend
 * chunks larger lists to stay under it instead of triggering a 422.
 */
export const BATCH_STATUS_MAX_IDS = 100

/**
 * Sort keys for the admin requests queue. Sent to the backend, which maps
 * them to a SQL `ORDER BY` — keep in sync with `_REQUEST_SORTS` in
 * backend/services/portal/requests.py.
 */
export const REQUEST_SORT = Object.freeze({
  RECENT: 'recent',
  OLDEST: 'oldest',
  TITLE: 'title',
} as const)

export type RequestSort = (typeof REQUEST_SORT)[keyof typeof REQUEST_SORT]

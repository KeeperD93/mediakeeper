/** What an administrator asks of the full recalculation, as the server names it (`backend/constants/full_recalc.py`). */
export const RECALC_WORK = Object.freeze({
  SIMULATE: 'simulate',
  APPLY: 'apply',
  UNDO: 'undo',
} as const)

export type RecalcWork = (typeof RECALC_WORK)[keyof typeof RECALC_WORK]

export const RECALC_STATE = Object.freeze({
  RUNNING: 'running',
  DONE: 'done',
  FAILED: 'failed',
  // By a restart of the server.
  INTERRUPTED: 'interrupted',
} as const)

export type RecalcState = (typeof RECALC_STATE)[keyof typeof RECALC_STATE]

/** Which members of a simulation to show. */
export const RECALC_FILTER = Object.freeze({
  ALL: 'all',
  TAKEN: 'taken',
  DOWN: 'down',
} as const)

export type RecalcFilter = (typeof RECALC_FILTER)[keyof typeof RECALC_FILTER]

/** While something runs, then while nothing does: another tab can start one, and what is missing comes in. */
export const RECALC_FOLLOW_MS = 2_000
export const RECALC_LOOK_AGAIN_MS = 60_000

/** Who declared a pause day of the day streaks, as the portal admin API names it. */
export const PAUSE_ORIGIN = Object.freeze({
  MANUAL: 'manual',
  AUTO: 'auto',
} as const)

export type PauseOrigin = (typeof PAUSE_ORIGIN)[keyof typeof PAUSE_ORIGIN]

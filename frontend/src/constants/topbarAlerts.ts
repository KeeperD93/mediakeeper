/** Sources of a line in the admin bell. */
export const TOPBAR_ALERT = Object.freeze({
  EMBY: 'emby',
  CHAT_REPORT: 'chat_report',
  FEEDBACK_PENDING: 'feedback_pending',
  ADULT_MARKS_PENDING: 'adult_marks_pending',
  SETUP_MISSING: 'setup_missing',
} as const)

export type TopbarAlertKind = (typeof TOPBAR_ALERT)[keyof typeof TOPBAR_ALERT]

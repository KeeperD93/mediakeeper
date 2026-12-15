/**
 * Badge shown beside a staff member's pseudo, as the API sends it (`badge`).
 * Mirrors backend constants/staff_badge.py: a value added there is added here,
 * with its label in both locales.
 */
export const STAFF_BADGE = Object.freeze({
  ADMIN: 'admin',
} as const)

export type StaffBadge = (typeof STAFF_BADGE)[keyof typeof STAFF_BADGE]

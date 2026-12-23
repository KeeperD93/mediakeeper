/**
 * Cinema-party event lifecycle, visibility, and invitation response enums.
 * Mirrored from the `events` / `event_invitations` tables on the backend.
 */
export const EVENT_STATUS = Object.freeze({
  SCHEDULED: 'scheduled',
  ENDED: 'ended',
  CANCELLED: 'cancelled',
} as const)

export type EventStatus = (typeof EVENT_STATUS)[keyof typeof EVENT_STATUS]

export const EVENT_KIND = Object.freeze({
  PUBLIC: 'public',
  PRIVATE: 'private',
} as const)

export type EventKind = (typeof EVENT_KIND)[keyof typeof EVENT_KIND]

export const INVITATION_STATUS = Object.freeze({
  PENDING: 'pending',
  ACCEPTED: 'accepted',
  DECLINED: 'declined',
  REMOVED: 'removed',
} as const)

export type InvitationStatus = (typeof INVITATION_STATUS)[keyof typeof INVITATION_STATUS]

/** The cinema room opens this long before the event (`ROOM_OPEN_BEFORE_MIN`). */
export const ROOM_OPEN_BEFORE_MS = 15 * 60 * 1000

/** Started, and not over yet: the server tells when it is. */
export function isUnderWay(
  event: { status: string; is_terminated: boolean; scheduled_at: string },
  now: number = Date.now(),
): boolean {
  return (
    event.status === EVENT_STATUS.SCHEDULED &&
    !event.is_terminated &&
    new Date(event.scheduled_at).getTime() <= now
  )
}

/** Error codes of the events API that a screen acts on, mirrored from the backend. */
export const EVENT_ERROR = Object.freeze({
  CANCELLED: 'event_cancelled',
  ENDED: 'event_ended',
  FORBIDDEN: 'forbidden',
  NOT_FOUND: 'not_found',
  NOT_MEMBER: 'not_member',
  REMOVED: 'removed_user',
  ROOM_FULL: 'room_full',
  ROOM_NOT_OPEN: 'room_not_open',
} as const)

/**
 * Who gets one of these while seated is shown out. Not `event_ended`: the time limit of
 * an event may fall in the middle of a marathon, and nobody is put out of that.
 */
export const SHOWN_OUT_ERRORS: readonly string[] = Object.freeze([
  EVENT_ERROR.CANCELLED,
  EVENT_ERROR.NOT_MEMBER,
  EVENT_ERROR.REMOVED,
])

export type EventError = (typeof EVENT_ERROR)[keyof typeof EVENT_ERROR]

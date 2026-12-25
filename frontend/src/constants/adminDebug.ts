/** The tabs of the debug page of the portal administration. */
export const DEBUG_TAB = Object.freeze({
  MEMBERS: 'members',
  CATALOGUE: 'catalogue',
  MAINTENANCE: 'maintenance',
} as const)

export type DebugTab = (typeof DEBUG_TAB)[keyof typeof DEBUG_TAB]

/**
 * Most XP one change can give or take, as the server takes it (`GrantXpRequest`):
 * `backend/tests/test_portal_xp_rates_parity.py` fails if they drift apart.
 */
export const MAX_XP_CHANGE = 100000

/** Which trophies to show of the member chosen there. */
export const TROPHY_FILTER = Object.freeze({
  ALL: 'all',
  HELD: 'held',
  MISSING: 'missing',
} as const)

export type TrophyFilter = (typeof TROPHY_FILTER)[keyof typeof TROPHY_FILTER]

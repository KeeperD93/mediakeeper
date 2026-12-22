/**
 * What earns XP, under the names the server's ledger keeps: the only actions a bonus
 * can multiply. `backend/tests/test_xp_actions_parity.py` fails if the two sides drift.
 */
export const XP_ACTIONS: readonly string[] = Object.freeze([
  'achievement_unlocked',
  'watch_movie',
  'watch_episode',
  'daily_login',
  'request_created',
])

/** The only ones left beside a library: a bonus limited to one just pays watched titles. */
export const WATCH_XP_ACTIONS: readonly string[] = Object.freeze(['watch_movie', 'watch_episode'])

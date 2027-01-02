/**
 * The smileys a member reacts to a news item with, in the order they show, under the names
 * of the server. The only emoji the application draws.
 * `backend/tests/test_news_activity_parity.py` fails if the two sides drift apart.
 */
export const NEWS_REACTION_SMILEY = Object.freeze({
  like: '👍',
  love: '❤️',
  laugh: '😂',
  wow: '😮',
  sad: '😢',
  party: '🎉',
} as const)

export type NewsReaction = keyof typeof NEWS_REACTION_SMILEY

/** Openings closer than this are one for the server: they are not sent. */
export const NEWS_OPENING_GAP_MS = 10_000

/** Why the server refuses a reaction: nothing was saved, and trying again will not help. */
export const NEWS_REFUSAL = Object.freeze({
  NOT_FOUND: 'not_found',
  OVER: 'news_over',
  REACTIONS_OFF: 'news_reactions_off',
} as const)

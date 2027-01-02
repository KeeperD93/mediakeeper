/**
 * The smileys a member reacts to a news item with, in the order they show, under the names
 * of the server.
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

/** Two presses of the same smiley closer than this are a double click, or a double tap. */
export const NEWS_DOUBLE_PRESS_MS = 500

/** Openings closer than this are one for the server: they are not sent. */
export const NEWS_OPENING_GAP_MS = 10_000

/** The lists behind the numbers of a news item: who saw it, opened it, reacted to it. */
export const NEWS_AUDIENCE = Object.freeze({
  SEEN: 'seen',
  OPENED: 'opened',
  REACTED: 'reacted',
} as const)

export type NewsAudience = (typeof NEWS_AUDIENCE)[keyof typeof NEWS_AUDIENCE]

/** Members one page of these lists holds. */
export const NEWS_AUDIENCE_PER_PAGE = 50

/** Where a news item stands, out of its days on show. */
export const NEWS_STATE = Object.freeze({
  SCHEDULED: 'scheduled',
  EXPIRED: 'expired',
} as const)

/** Why the server refuses a reaction: nothing was saved, and trying again will not help. */
export const NEWS_REFUSAL = Object.freeze({
  NOT_FOUND: 'not_found',
  OVER: 'news_over',
  REACTIONS_OFF: 'news_reactions_off',
  ANOTHER_ACCOUNT: 'news_another_account',
} as const)

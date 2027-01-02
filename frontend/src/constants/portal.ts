import { REQUEST_STATUS } from '@/constants/requests'

/**
 * Portal tab / route-name identifiers. Must stay in sync with the
 * `name:` fields declared in `router/index.js` for the `/portal/*`
 * children — the nav components (PortalNav, PortalBottomNav,
 * usePortalNav) compare against these strings to highlight the active
 * tab.
 */
export const PORTAL_TAB = Object.freeze({
  HOME: 'portal-home',
  ME: 'portal-me',
  TICKETS: 'portal-tickets',
  TICKET_DETAIL: 'portal-ticket-detail',
  REQUESTS: 'portal-requests',
  LISTS: 'portal-lists',
  LEADERBOARD: 'portal-leaderboard',
  ROOM: 'portal-rooms',
  MEDIA_DETAIL: 'portal-media-detail',
  CATEGORY: 'portal-category',
  SETTINGS: 'portal-settings',
  CHANGELOG: 'portal-changelog',
  NEWS: 'portal-news',
  WRAPPED: 'portal-wrapped',
} as const)

/** Browse page a category route reads, as its `:type` parameter. */
export const PORTAL_CATEGORY = Object.freeze({
  RECENTLY_ADDED: 'recently-added',
} as const)

/**
 * What a portal address asks to open over its page, as `?open=…`: none of them has a
 * page of its own. The addresses of the pushed messages carry these words too.
 */
export const PORTAL_OVERLAY = Object.freeze({
  DIGEST: 'digest',
  CHAT: 'chat',
  BELL: 'notifications',
  EVENT: 'event',
  TROPHY: 'trophy',
} as const)

export type PortalTab = (typeof PORTAL_TAB)[keyof typeof PORTAL_TAB]

/** Player level bounds, same as the server: every player starts at the first level. */
export const MIN_LEVEL = 1
export const MAX_LEVEL = 50

/**
 * What an action pays, as the server pays it: the single place the portal reads
 * these amounts from, so no screen spells a figure of its own.
 * `backend/tests/test_portal_xp_rates_parity.py` fails if they drift apart.
 */
export const PORTAL_XP_RATES = Object.freeze({
  /** Per hour of a movie or an episode watched through (`WATCH_XP_PER_HOUR`). */
  WATCH_PER_HOUR: 20,
  /** Per request made (`XP_TABLE["request_created"]`). */
  REQUEST: 5,
  /** Most a day of requests can pay (`DAILY_REQUEST_XP_CAP`). */
  REQUEST_DAILY_CAP: 25,
  /** Per day with a visit, at the first one (`XP_TABLE["daily_login"]`). */
  DAILY_VISIT: 10,
  /** Per poll answered, when it asks everyone (`XP_TABLE["poll_answered"]`). */
  POLL_ANSWER: 100,
} as const)

/** Rank tier of a player by level, lowest first (server `tier_for_level`). */
export const RANK_TIER = Object.freeze({
  BRONZE: 'bronze',
  SILVER: 'silver',
  GOLD: 'gold',
  PLATINUM: 'platinum',
  DIAMOND: 'diamond',
  MASTER: 'master',
  LEGENDARY: 'legendary',
} as const)

export type RankTier = (typeof RANK_TIER)[keyof typeof RANK_TIER]

/**
 * Person filmography role filter — also the `role` query param used when
 * deep-linking into the person page from detail carousels / cast lists.
 */
export const PERSON_ROLE = Object.freeze({
  ALL: 'all',
  DIRECTOR: 'director',
  ACTING: 'acting',
} as const)

export type PersonRole = (typeof PERSON_ROLE)[keyof typeof PERSON_ROLE]

/**
 * Library availability of a title returned by the portal availability check:
 * a series is `partial` while aired episodes are still missing from Emby.
 */
export const AVAILABILITY = Object.freeze({
  FULL: 'full',
  PARTIAL: 'partial',
} as const)

export type Availability = (typeof AVAILABILITY)[keyof typeof AVAILABILITY]

/**
 * The viewer's playback state of a title (`watch_status` on the items of
 * the profile carousels).
 */
export const WATCH_STATUS = Object.freeze({
  WATCHED: 'watched',
  IN_PROGRESS: 'in_progress',
} as const)

export type WatchStatus = (typeof WATCH_STATUS)[keyof typeof WATCH_STATUS]

/**
 * What a poster's ribbon shows: where the title's request stands, the
 * blacklist marker, or the viewer's playback state.
 */
export const POSTER_STATUS = Object.freeze({
  PENDING: REQUEST_STATUS.PENDING,
  APPROVED: REQUEST_STATUS.APPROVED,
  REJECTED: REQUEST_STATUS.REJECTED,
  BLACKLISTED: 'blacklisted',
  WATCHED: WATCH_STATUS.WATCHED,
  IN_PROGRESS: WATCH_STATUS.IN_PROGRESS,
} as const)

export type PosterStatus = (typeof POSTER_STATUS)[keyof typeof POSTER_STATUS]

/** Ribbon colour (portal token) and label of each poster status. */
export const POSTER_STATUS_RIBBON: Readonly<
  Record<PosterStatus, Readonly<{ color: string; labelKey: string }>>
> = Object.freeze({
  [POSTER_STATUS.PENDING]: {
    color: 'var(--portal-color-warning)',
    labelKey: 'portal.posterCard.statusPending',
  },
  [POSTER_STATUS.APPROVED]: {
    color: 'var(--portal-color-success)',
    labelKey: 'portal.posterCard.statusApproved',
  },
  [POSTER_STATUS.REJECTED]: {
    color: 'var(--portal-color-error)',
    labelKey: 'portal.posterCard.statusRejected',
  },
  [POSTER_STATUS.BLACKLISTED]: {
    color: 'var(--portal-color-neutral-dark)',
    labelKey: 'portal.posterCard.statusBlacklisted',
  },
  [POSTER_STATUS.WATCHED]: {
    color: 'var(--portal-color-premium)',
    labelKey: 'portal.posterCard.statusWatched',
  },
  [POSTER_STATUS.IN_PROGRESS]: {
    color: 'var(--portal-color-info)',
    labelKey: 'portal.posterCard.statusInProgress',
  },
})

/**
 * Avatar frames a Master trophy unlocks, as `avatar_effect` stores them: one per
 * category of trophies.
 */
export const AVATAR_EFFECTS = Object.freeze([
  'watching',
  'dedication',
  'diversity',
  'special',
  'community',
  'ranking',
  'meta',
] as const)

export type AvatarEffect = (typeof AVATAR_EFFECTS)[number]

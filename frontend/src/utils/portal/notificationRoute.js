import { NOTIF_TYPE } from '@/constants/notifications'
import { PORTAL_CATEGORY, PORTAL_OVERLAY, PORTAL_TAB } from '@/constants/portal'

const mediaPage = p =>
  p.tmdb_id && p.media_type
    ? { name: PORTAL_TAB.MEDIA_DETAIL, params: { type: p.media_type, id: p.tmdb_id } }
    : null
const ticketPage = p =>
  p.ticket_id ? { name: PORTAL_TAB.TICKET_DETAIL, params: { id: p.ticket_id } } : null
const listsPage = () => ({ name: PORTAL_TAB.LISTS })
// The trophy wall and the level bar live there; neither has a page of its own.
const ownProfile = () => ({ name: PORTAL_TAB.ME })
const leaderboard = () => ({ name: PORTAL_TAB.LEADERBOARD })
const digest = () => ({ name: PORTAL_TAB.HOME, query: { open: PORTAL_OVERLAY.DIGEST } })
const poll = p => ({
  name: PORTAL_TAB.HOME,
  query: { open: PORTAL_OVERLAY.DIGEST, [PORTAL_OVERLAY.DIGEST]: p.poll_id },
})
const chatPanel = () => ({ name: PORTAL_TAB.HOME, query: { open: PORTAL_OVERLAY.CHAT } })
const settingsTab = tab => () => ({ name: PORTAL_TAB.SETTINGS, hash: `#${tab}` })
const accountTab = settingsTab('account')

const ROUTES = Object.freeze({
  [NOTIF_TYPE.REQUEST_APPROVED]: mediaPage,
  [NOTIF_TYPE.REQUEST_AVAILABLE]: mediaPage,
  [NOTIF_TYPE.REQUEST_REJECTED]: mediaPage,
  [NOTIF_TYPE.REQUEST_SEASON_AVAILABLE]: mediaPage,
  [NOTIF_TYPE.TICKET_CREATED]: ticketPage,
  [NOTIF_TYPE.TICKET_ANSWERED]: ticketPage,
  [NOTIF_TYPE.TICKET_REPLIED]: ticketPage,
  [NOTIF_TYPE.TICKET_RESOLVED]: ticketPage,
  // No page per list to deep-link to.
  [NOTIF_TYPE.LIST_COPIED]: listsPage,
  [NOTIF_TYPE.LIST_CONTRIBUTOR_ADDED]: listsPage,
  [NOTIF_TYPE.LIST_TITLE_ADDED]: listsPage,
  // A title that landed opens its own page; a batch of them, the lists it came from.
  [NOTIF_TYPE.LIST_ITEM_AVAILABLE]: p => mediaPage(p) ?? listsPage(),
  [NOTIF_TYPE.FOLLOWED_SERIES]: mediaPage,
  [NOTIF_TYPE.AWAITED_FILM]: mediaPage,
  [NOTIF_TYPE.FAVORITE_GENRE_ADDED]: () => ({
    name: PORTAL_TAB.CATEGORY,
    params: { type: PORTAL_CATEGORY.RECENTLY_ADDED },
  }),
  [NOTIF_TYPE.ACHIEVEMENT_UNLOCKED]: ownProfile,
  [NOTIF_TYPE.LEVEL_UP]: ownProfile,
  [NOTIF_TYPE.STREAK_AT_RISK]: ownProfile,
  [NOTIF_TYPE.LEADERBOARD_TOP3]: leaderboard,
  [NOTIF_TYPE.LEADERBOARD_MONTH]: leaderboard,
  [NOTIF_TYPE.YEAR_IN_REVIEW]: p => ({ name: PORTAL_TAB.WRAPPED, query: { year: p.year } }),
  // Told in full by today's digest, on the home page.
  [NOTIF_TYPE.XP_BOOST_STARTED]: () => ({ name: PORTAL_TAB.HOME }),
  [NOTIF_TYPE.NEW_DEVICE]: accountTab,
  [NOTIF_TYPE.SIGN_IN_REFUSED]: accountTab,
  [NOTIF_TYPE.PASSWORD_CHANGED]: accountTab,
  [NOTIF_TYPE.ACCESS_ENDING]: accountTab,
  [NOTIF_TYPE.DISPLAY_NAME_RESET]: settingsTab('identity'),
  // Read once the portal is back.
  [NOTIF_TYPE.MAINTENANCE_STARTED]: () => ({ name: PORTAL_TAB.HOME }),
  // Neither the news nor the polls have a page: today's digest holds them, and turns to
  // the poll it is about.
  [NOTIF_TYPE.NEWS_PUBLISHED]: digest,
  [NOTIF_TYPE.POLL_OPENED]: poll,
  [NOTIF_TYPE.POLL_REMINDER]: poll,
  [NOTIF_TYPE.POLL_RESULT]: poll,
  [NOTIF_TYPE.PORTAL_VERSION]: () => ({ name: PORTAL_TAB.CHANGELOG }),
  [NOTIF_TYPE.CHAT_MENTION]: chatPanel,
  // Named by its title, it was a bug or a suggestion, which has no page to follow.
  [NOTIF_TYPE.REPORT_HANDLED]: p => (p.title ? { name: PORTAL_TAB.HOME } : chatPanel()),
  [NOTIF_TYPE.NEW_REQUEST]: () => ({ name: PORTAL_TAB.REQUESTS }),
  // The three pages below are the backoffice's, whose accounts alone are told.
  [NOTIF_TYPE.DUPLICATE_FOUND]: () => ({ name: 'duplicates' }),
  [NOTIF_TYPE.HEALTH_PROBLEM]: () => ({ name: 'health' }),
  [NOTIF_TYPE.ACCOUNT_EXPIRED]: () => ({ name: 'requests-users' }),
  [NOTIF_TYPE.EVENT_ROOM_OPEN]: p =>
    p.event_id ? { name: PORTAL_TAB.ROOM, params: { id: p.event_id } } : null,
})

/**
 * The route a click on this notification opens, or `null` when it has none:
 * the other event notifications open their detail in place.
 */
export function routeForNotification(n) {
  return ROUTES[n.type]?.(n.payload || {}) ?? null
}

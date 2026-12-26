import {
  AtSign,
  Bell,
  CalendarCheck,
  CalendarClock,
  CalendarDays,
  ClipboardCheck,
  Copy,
  Film,
  Flag,
  Flame,
  HeartPulse,
  KeyRound,
  ListPlus,
  Medal,
  Megaphone,
  MessageSquare,
  MonitorSmartphone,
  Newspaper,
  Rocket,
  ShieldAlert,
  Sparkles,
  Target,
  TicketCheck,
  TrendingUp,
  Trophy,
  Tv,
  UserPen,
  UserX,
  Vote,
  Wrench,
  Zap,
} from 'lucide-vue-next'
import { NOTIF_TYPE } from '@/constants/notifications'
import { localizedDate } from '@/utils/datetime'
import { localizedNumber } from '@/utils/localizedNumber'

/**
 * Lucide component used to prefix a notification row in the bell popup.
 * Falls back to the generic Bell glyph when the type is unknown so the
 * UI never renders an empty slot.
 */
export function iconComponentForNotification(type) {
  if (!type) return Bell
  if (type === NOTIF_TYPE.ACHIEVEMENT_UNLOCKED) return Trophy
  if (type === NOTIF_TYPE.LEVEL_UP) return TrendingUp
  if (type === NOTIF_TYPE.XP_BOOST_STARTED) return Zap
  if (type === NOTIF_TYPE.STREAK_AT_RISK) return Flame
  if (type === NOTIF_TYPE.LEADERBOARD_TOP3 || type === NOTIF_TYPE.LEADERBOARD_MONTH) return Medal
  if (type === NOTIF_TYPE.YEAR_IN_REVIEW) return CalendarDays
  if (type === NOTIF_TYPE.FAVORITE_GENRE_ADDED) return Sparkles
  if (type === NOTIF_TYPE.FOLLOWED_SERIES) return Tv
  if (type === NOTIF_TYPE.AWAITED_FILM) return CalendarCheck
  if (type === NOTIF_TYPE.NEW_DEVICE) return MonitorSmartphone
  if (type === NOTIF_TYPE.SIGN_IN_REFUSED) return ShieldAlert
  if (type === NOTIF_TYPE.PASSWORD_CHANGED) return KeyRound
  if (type === NOTIF_TYPE.DISPLAY_NAME_RESET) return UserPen
  if (type === NOTIF_TYPE.ACCESS_ENDING) return CalendarClock
  if (type === NOTIF_TYPE.MAINTENANCE_STARTED) return Wrench
  if (type === NOTIF_TYPE.NEWS_PUBLISHED) return Newspaper
  if (type === NOTIF_TYPE.PORTAL_VERSION) return Rocket
  if (type.startsWith('poll_')) return Vote
  if (type === NOTIF_TYPE.CHAT_MENTION) return AtSign
  if (type === NOTIF_TYPE.REPORT_HANDLED) return ClipboardCheck
  if (type === NOTIF_TYPE.NEW_REQUEST) return Target
  if (type === NOTIF_TYPE.DUPLICATE_FOUND) return Copy
  if (type === NOTIF_TYPE.HEALTH_PROBLEM) return HeartPulse
  if (type === NOTIF_TYPE.ACCOUNT_EXPIRED) return UserX
  if (type === NOTIF_TYPE.CHAT_MESSAGE_REPORTED) return Flag
  if (type === NOTIF_TYPE.ADMIN_MESSAGE) return Megaphone
  if (type.startsWith('event_')) return Film
  if (type.startsWith('request_')) return Target
  if (type.startsWith('ticket_')) return TicketCheck
  if (type.startsWith('list_')) return ListPlus
  if (type.startsWith('chat_')) return MessageSquare
  return Bell
}

/**
 * Translate a notification into the short human-readable label shown
 * in the bell popup. Uses the caller's `t` function so we keep full
 * control of the i18n locale and avoid re-instantiating a composable
 * in a pure helper. Falls back to the raw `type` string for unknown
 * events — that way a new server-side type never renders blank while
 * we wait for the matching translation key to ship.
 */
export function labelForNotification(n, t) {
  const p = n.payload || {}
  switch (n.type) {
    case 'event_invitation':
      return t('portal.notifications.tpl.invitation', { from: p.from || '?', title: p.title || '' })
    case 'event_accepted':
      return t('portal.notifications.tpl.accepted', { from: p.from || '?', title: p.title || '' })
    case 'event_declined':
      return t('portal.notifications.tpl.declined', { from: p.from || '?', title: p.title || '' })
    case 'event_modified':
      return t('portal.notifications.tpl.modified', { title: p.title || '' })
    case 'event_cancelled':
      return t('portal.notifications.tpl.cancelled', { title: p.title || '' })
    case 'event_removed':
      return t('portal.notifications.tpl.removed', { title: p.title || '' })
    case NOTIF_TYPE.EVENT_ROOM_OPEN: {
      // Counted as it is read: the row stays in the bell long after the start.
      const minutes = Math.ceil((new Date(p.scheduled_at) - Date.now()) / 60000)
      return minutes > 0
        ? t('portal.notifications.tpl.roomOpen', { title: p.title || '', minutes })
        : t('portal.notifications.tpl.roomOpened', { title: p.title || '' })
    }
    case NOTIF_TYPE.REQUEST_APPROVED:
      return t('portal.notifications.tpl.requestApproved', { title: p.title || '' })
    case NOTIF_TYPE.REQUEST_AVAILABLE:
      return t('portal.notifications.tpl.requestAvailable', { title: p.title || '' })
    case NOTIF_TYPE.REQUEST_REJECTED:
      return p.reason
        ? t('portal.notifications.tpl.requestRejectedReason', {
            title: p.title || '',
            reason: p.reason,
          })
        : t('portal.notifications.tpl.requestRejected', { title: p.title || '' })
    case NOTIF_TYPE.REQUEST_SEASON_AVAILABLE:
      return t('portal.notifications.tpl.requestSeasonAvailable', {
        season: p.season ?? '?',
        title: p.title || '',
      })
    // One title names it, several only say how many: a batch of arrivals is
    // told in a single row.
    case NOTIF_TYPE.LIST_ITEM_AVAILABLE:
      return p.count > 1
        ? t('portal.notifications.tpl.listItemsAvailable', { n: localizedNumber(p.count) })
        : t('portal.notifications.tpl.listItemAvailable', { title: p.title || '' })
    // The figure reads in the language of the app, and picks the plural form.
    case NOTIF_TYPE.FAVORITE_GENRE_ADDED:
      return t(
        'portal.notifications.tpl.favoriteGenreAdded',
        { n: localizedNumber(p.count ?? 0) },
        p.count ?? 0,
      )
    case NOTIF_TYPE.FOLLOWED_SERIES:
      return t(
        'portal.notifications.tpl.followedSeries',
        { title: p.title || '', n: localizedNumber(p.count ?? 0) },
        p.count ?? 0,
      )
    // The same reminder speaks twice: the day it comes out, then once it is here.
    case NOTIF_TYPE.AWAITED_FILM:
      return p.in_library
        ? t('portal.notifications.tpl.awaitedFilmArrived', { title: p.title || '' })
        : t('portal.notifications.tpl.awaitedFilmOut', { title: p.title || '' })
    case NOTIF_TYPE.TICKET_CREATED:
      return t('portal.notifications.tpl.ticketCreated', { title: p.title || '' })
    case NOTIF_TYPE.TICKET_ANSWERED:
      return t('portal.notifications.tpl.ticketAnswered', { title: p.title || '' })
    case NOTIF_TYPE.TICKET_REPLIED:
      return t('portal.notifications.tpl.ticketReplied', { title: p.title || '' })
    case NOTIF_TYPE.TICKET_RESOLVED:
      return t('portal.notifications.tpl.ticketResolved', { title: p.title || '' })
    case NOTIF_TYPE.CHAT_MESSAGE_REPORTED:
      return t('portal.notifications.tpl.chatMessageReported', {
        from: p.reporter_name || '?',
        excerpt: p.excerpt || '',
      })
    case NOTIF_TYPE.ADMIN_MESSAGE:
      return t('portal.notifications.tpl.adminMessage', { title: p.title || '' })
    case NOTIF_TYPE.LIST_COPIED:
      return t('portal.notifications.tpl.listCopied')
    case NOTIF_TYPE.LIST_CONTRIBUTOR_ADDED:
      return t('portal.notifications.tpl.listContributorAdded')
    case NOTIF_TYPE.LIST_TITLE_ADDED:
      return t(
        'portal.notifications.tpl.listTitleAdded',
        { title: p.title || '', n: localizedNumber(p.count ?? 0) },
        p.count ?? 0,
      )
    // The trophy's own name is an i18n key, read in the reader's language
    // rather than frozen in the payload when it was unlocked.
    case NOTIF_TYPE.ACHIEVEMENT_UNLOCKED:
      return t('portal.notifications.tpl.achievementUnlocked', {
        name: p.name_key ? t(p.name_key) : '?',
      })
    case NOTIF_TYPE.LEVEL_UP:
      return t('portal.notifications.tpl.levelUp', { level: p.level ?? '?' })
    case NOTIF_TYPE.XP_BOOST_STARTED:
      return t('portal.notifications.tpl.xpBoostStarted', {
        name: p.name ?? '?',
        multiplier: p.multiplier ?? '?',
      })
    case NOTIF_TYPE.STREAK_AT_RISK:
      return t('portal.notifications.tpl.streakAtRisk', { days: p.days ?? '?' })
    case NOTIF_TYPE.LEADERBOARD_TOP3:
      return t('portal.notifications.tpl.leaderboardTop3', { rank: p.rank ?? '?' })
    case NOTIF_TYPE.LEADERBOARD_MONTH:
      // The XP figure reads in the language of the app, thousands and all.
      return t('portal.notifications.tpl.leaderboardMonth', {
        rank: p.rank ?? '?',
        xp: p.xp == null ? '?' : localizedNumber(p.xp),
      })
    case NOTIF_TYPE.YEAR_IN_REVIEW:
      return t('portal.notifications.tpl.yearInReview', { year: p.year ?? '?' })
    // A browser the server could not name is told as such, not left blank.
    case NOTIF_TYPE.NEW_DEVICE:
      return p.device
        ? t('portal.notifications.tpl.newDevice', { device: p.device })
        : t('portal.notifications.tpl.newDeviceUnknown')
    case NOTIF_TYPE.SIGN_IN_REFUSED:
      return t('portal.notifications.tpl.signInRefused')
    case NOTIF_TYPE.PASSWORD_CHANGED:
      return t('portal.notifications.tpl.passwordChanged')
    case NOTIF_TYPE.DISPLAY_NAME_RESET:
      return t('portal.notifications.tpl.displayNameReset')
    // The date rather than the days left: it stays true however late it is read.
    case NOTIF_TYPE.ACCESS_ENDING:
      return t('portal.notifications.tpl.accessEnding', { date: localizedDate(p.ends_at) })
    case NOTIF_TYPE.MAINTENANCE_STARTED:
      return t('portal.notifications.tpl.maintenanceStarted')
    case NOTIF_TYPE.NEWS_PUBLISHED:
      return p.count > 1
        ? t('portal.notifications.tpl.newsPiledUp', { n: localizedNumber(p.count) })
        : t('portal.notifications.tpl.newsPublished', { title: p.title || '' })
    case NOTIF_TYPE.PORTAL_VERSION:
      return t('portal.notifications.tpl.portalVersion', { version: p.version ?? '?' })
    case NOTIF_TYPE.POLL_OPENED:
      return t('portal.notifications.tpl.pollOpened', { title: p.title || '' })
    case NOTIF_TYPE.POLL_REMINDER:
      return t('portal.notifications.tpl.pollWaiting', { title: p.title || '' })
    case NOTIF_TYPE.POLL_RESULT:
      return t('portal.notifications.tpl.pollResult', { title: p.title || '' })
    case NOTIF_TYPE.CHAT_MENTION:
      return t('portal.notifications.tpl.chatMention', { from: p.from || '?' })
    // A bug or a suggestion has a title, a message of the chat has none.
    case NOTIF_TYPE.REPORT_HANDLED:
      return p.title
        ? t('portal.notifications.tpl.reportHandled', { title: p.title })
        : t('portal.notifications.tpl.chatReportHandled')
    case NOTIF_TYPE.NEW_REQUEST:
      return t('portal.notifications.tpl.newRequest', { title: p.title || '' })
    case NOTIF_TYPE.DUPLICATE_FOUND:
      return p.count > 1
        ? t('portal.notifications.tpl.duplicatesFound', { n: localizedNumber(p.count) })
        : t('portal.notifications.tpl.duplicateFound', { title: p.title || '' })
    case NOTIF_TYPE.HEALTH_PROBLEM:
      return p.count > 1
        ? t('portal.notifications.tpl.healthProblems', { n: localizedNumber(p.count) })
        : t('portal.notifications.tpl.healthProblem', { title: p.title || '' })
    case NOTIF_TYPE.ACCOUNT_EXPIRED:
      return t('portal.notifications.tpl.accountExpired', { name: p.name || '?' })
    default:
      return n.type
  }
}

/** What an administrator wrote under their title: the bell is the one place it is read. */
export function messageOfNotification(n) {
  return n.type === NOTIF_TYPE.ADMIN_MESSAGE ? n.payload?.body || '' : ''
}

/**
 * Relative time helper — "now", "5 min", "2 h", then the localised date.
 * Receives `t` the same way as `labelForNotification` so both callers
 * share one i18n pipeline.
 */
export function timeAgoForNotification(iso, t) {
  if (!iso) return ''
  const d = new Date(iso)
  const diff = (Date.now() - d.getTime()) / 1000
  if (diff < 60) return t('portal.notifications.now')
  if (diff < 3600) return `${Math.floor(diff / 60)} min`
  if (diff < 86400) return `${Math.floor(diff / 3600)} h`
  return localizedDate(d)
}

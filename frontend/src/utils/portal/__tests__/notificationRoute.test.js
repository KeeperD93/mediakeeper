import { describe, it, expect } from 'vitest'
import { NOTIF_TYPE } from '@/constants/notifications'
import { adminRoutes } from '@/router/routes/admin'
import { portalRoutes } from '@/router/routes/portal'
import { routeForNotification } from '@/utils/portal/notificationRoute'

const ticket = { name: 'portal-ticket-detail', params: { id: 9 } }
const chat = { name: 'portal-home', query: { open: 'chat' } }
const account = { name: 'portal-settings', hash: '#account' }
const digest = { name: 'portal-home', query: { open: 'digest' } }
const poll = { name: 'portal-home', query: { open: 'digest', digest: 7 } }
const page = (type, id) => ({ name: 'portal-media-detail', params: { type, id } })

describe('routeForNotification', () => {
  it.each([
    [NOTIF_TYPE.TICKET_CREATED, { ticket_id: 9 }, ticket],
    [NOTIF_TYPE.TICKET_ANSWERED, { ticket_id: 9 }, ticket],
    [NOTIF_TYPE.TICKET_REPLIED, { ticket_id: 9 }, ticket],
    [NOTIF_TYPE.TICKET_RESOLVED, { ticket_id: 9 }, ticket],
    [NOTIF_TYPE.LIST_COPIED, {}, { name: 'portal-lists' }],
    [NOTIF_TYPE.LIST_CONTRIBUTOR_ADDED, {}, { name: 'portal-lists' }],
    [NOTIF_TYPE.LIST_TITLE_ADDED, { list_id: 5 }, { name: 'portal-lists' }],
    [NOTIF_TYPE.FOLLOWED_SERIES, { tmdb_id: 5, media_type: 'tv', count: 2 }, page('tv', 5)],
    [NOTIF_TYPE.AWAITED_FILM, { tmdb_id: 6, media_type: 'movie' }, page('movie', 6)],
    [NOTIF_TYPE.YEAR_IN_REVIEW, { year: 2026 }, { name: 'portal-wrapped', query: { year: 2026 } }],
    [NOTIF_TYPE.NEW_DEVICE, { device: 'Firefox · Linux' }, account],
    [NOTIF_TYPE.SIGN_IN_REFUSED, {}, account],
    [NOTIF_TYPE.PASSWORD_CHANGED, {}, account],
    [NOTIF_TYPE.ACCESS_ENDING, { ends_at: '2026-01-31T12:00:00Z' }, account],
    [NOTIF_TYPE.DISPLAY_NAME_RESET, {}, { name: 'portal-settings', hash: '#identity' }],
    [NOTIF_TYPE.MAINTENANCE_STARTED, {}, { name: 'portal-home' }],
    [NOTIF_TYPE.NEWS_PUBLISHED, { news_id: 4, title: 'Test news' }, digest],
    [NOTIF_TYPE.POLL_OPENED, { poll_id: 7, title: 'Which movie?' }, poll],
    [NOTIF_TYPE.POLL_REMINDER, { poll_id: 7, title: 'Which movie?' }, poll],
    [NOTIF_TYPE.POLL_RESULT, { poll_id: 7, title: 'Which movie?' }, poll],
    [NOTIF_TYPE.PORTAL_VERSION, { version: '1.2.3' }, { name: 'portal-changelog' }],
    [NOTIF_TYPE.CHAT_MENTION, { from: 'Alice' }, chat],
    [NOTIF_TYPE.REPORT_HANDLED, {}, chat],
    [NOTIF_TYPE.REPORT_HANDLED, { title: 'Test report' }, { name: 'portal-home' }],
    [NOTIF_TYPE.NEW_REQUEST, { title: 'Test Movie' }, { name: 'portal-requests' }],
    [NOTIF_TYPE.DUPLICATE_FOUND, { count: 2 }, { name: 'duplicates' }],
    [NOTIF_TYPE.HEALTH_PROBLEM, { count: 2 }, { name: 'health' }],
    [NOTIF_TYPE.ACCOUNT_EXPIRED, { name: 'Alice' }, { name: 'requests-users' }],
  ])('%s leads to its page', (type, payload, route) => {
    expect(routeForNotification({ type, payload })).toEqual(route)
  })

  it.each([NOTIF_TYPE.REQUEST_APPROVED, NOTIF_TYPE.TICKET_REPLIED, NOTIF_TYPE.EVENT_ROOM_OPEN])(
    '%s goes nowhere once its payload lost what the page needs',
    type => {
      expect(routeForNotification({ type, payload: {} })).toBeNull()
      expect(routeForNotification({ type, payload: null })).toBeNull()
    },
  )

  it('only names pages that exist', () => {
    const pages = new Set([...adminRoutes, ...portalRoutes].map(route => route.name))
    const payload = { tmdb_id: 1, media_type: 'tv', ticket_id: 1, event_id: 1 }

    const named = Object.values(NOTIF_TYPE)
      .map(type => routeForNotification({ type, payload })?.name)
      .filter(Boolean)

    expect(named.length).toBeGreaterThan(20)
    expect(named.filter(name => !pages.has(name))).toEqual([])
  })

  it('leaves the events that open in place, and the types it does not know', () => {
    expect(routeForNotification({ type: 'event_invitation', payload: { event_id: 3 } })).toBeNull()
    expect(routeForNotification({ type: 'totally_unknown', payload: {} })).toBeNull()
  })
})

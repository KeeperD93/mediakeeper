import { describe, it, expect } from 'vitest'
import { NOTIF_TYPE } from '@/constants/notifications'
import { routeForNotification } from '@/utils/portal/notificationRoute'

const ticket = { name: 'portal-ticket-detail', params: { id: 9 } }
const chat = { name: 'portal-home', query: { open: 'chat' } }
const account = { name: 'portal-settings', hash: '#account' }

describe('routeForNotification', () => {
  it.each([
    [NOTIF_TYPE.TICKET_CREATED, { ticket_id: 9 }, ticket],
    [NOTIF_TYPE.TICKET_REPLIED, { ticket_id: 9 }, ticket],
    [NOTIF_TYPE.TICKET_RESOLVED, { ticket_id: 9 }, ticket],
    [NOTIF_TYPE.LIST_COPIED, {}, { name: 'portal-lists' }],
    [NOTIF_TYPE.LIST_CONTRIBUTOR_ADDED, {}, { name: 'portal-lists' }],
    [NOTIF_TYPE.NEW_DEVICE, { device: 'Firefox · Linux' }, account],
    [NOTIF_TYPE.SIGN_IN_REFUSED, {}, account],
    [NOTIF_TYPE.PASSWORD_CHANGED, {}, account],
    [NOTIF_TYPE.ACCESS_ENDING, { ends_at: '2026-01-31T12:00:00Z' }, account],
    [NOTIF_TYPE.DISPLAY_NAME_RESET, {}, { name: 'portal-settings', hash: '#identity' }],
    [NOTIF_TYPE.MAINTENANCE_STARTED, {}, { name: 'portal-home' }],
    [
      NOTIF_TYPE.NEWS_PUBLISHED,
      { news_id: 4, title: 'Test news' },
      { name: 'portal-home', query: { open: 'digest' } },
    ],
    [NOTIF_TYPE.PORTAL_VERSION, { version: '1.2.3' }, { name: 'portal-changelog' }],
    [NOTIF_TYPE.CHAT_MENTION, { from: 'Alice' }, chat],
    [NOTIF_TYPE.REPORT_HANDLED, {}, chat],
    [NOTIF_TYPE.REPORT_HANDLED, { title: 'Test report' }, { name: 'portal-home' }],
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

  it('leaves the events that open in place, and the types it does not know', () => {
    expect(routeForNotification({ type: 'event_invitation', payload: { event_id: 3 } })).toBeNull()
    expect(routeForNotification({ type: 'totally_unknown', payload: {} })).toBeNull()
  })
})

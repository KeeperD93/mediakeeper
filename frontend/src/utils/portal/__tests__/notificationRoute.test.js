import { describe, it, expect } from 'vitest'
import { NOTIF_TYPE } from '@/constants/notifications'
import { routeForNotification } from '@/utils/portal/notificationRoute'

const ticket = { name: 'portal-ticket-detail', params: { id: 9 } }

describe('routeForNotification', () => {
  it.each([
    [NOTIF_TYPE.TICKET_CREATED, { ticket_id: 9 }, ticket],
    [NOTIF_TYPE.TICKET_REPLIED, { ticket_id: 9 }, ticket],
    [NOTIF_TYPE.TICKET_RESOLVED, { ticket_id: 9 }, ticket],
    [NOTIF_TYPE.LIST_COPIED, {}, { name: 'portal-lists' }],
    [NOTIF_TYPE.LIST_CONTRIBUTOR_ADDED, {}, { name: 'portal-lists' }],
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

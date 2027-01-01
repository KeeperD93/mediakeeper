/**
 * Dashboard cards about the portal: the numbers of the server, or none. An administrator
 * the portal is closed to read "0 pending, no event scheduled" while requests waited.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const fetchApiResponse = vi.hoisted(() => vi.fn())
vi.mock('@/composables/useApi', () => ({ fetchApiResponse }))
vi.mock('vue-router', () => ({ useRouter: () => ({ push: vi.fn() }) }))

import PortalEngagementCard from '@/components/dashboard/widgets/PortalEngagementCard.vue'
import PortalUpcomingEventsCard from '@/components/dashboard/widgets/PortalUpcomingEventsCard.vue'
import RequestsActionCard from '@/components/dashboard/widgets/RequestsActionCard.vue'

const REQUESTS = {
  pending_requests: 3,
  open_tickets: 2,
  approved_this_week: 0,
  rejected_this_week: 1,
}
const ACTIVITY = { new_lists: 4, achievements_unlocked: 0, chat_messages: 5, reviews: 6 }
const answers = body => async () => ({ ok: true, json: async () => body })
const NO_NUMBERS = ['—', '—', '—', '—']

async function open(card) {
  const wrapper = mount(card)
  await flushPromises()
  return wrapper
}
const numbers = wrapper => wrapper.findAll('.st-tile-val').map(tile => tile.text())

const FAILURES = [
  ['refuses', async () => ({ ok: false, status: 401 })],
  ['cannot be reached', async () => Promise.reject(new TypeError('Failed to fetch'))],
  [
    'answers something unreadable',
    async () => ({ ok: true, json: async () => JSON.parse('<html>') }),
  ],
]

beforeEach(() => {
  fetchApiResponse.mockReset()
})

describe('dashboard cards about the portal', () => {
  it('show the numbers of the server, a real zero included', async () => {
    fetchApiResponse.mockImplementation(answers(REQUESTS))
    expect(numbers(await open(RequestsActionCard))).toEqual(['3', '2', '0', '1'])

    fetchApiResponse.mockImplementation(answers(ACTIVITY))
    expect(numbers(await open(PortalEngagementCard))).toEqual(['4', '0', '5', '6'])
  })

  it.each(FAILURES)('show none when the server %s', async (_, failure) => {
    fetchApiResponse.mockImplementation(failure)

    expect(numbers(await open(RequestsActionCard))).toEqual(NO_NUMBERS)
    expect(numbers(await open(PortalEngagementCard))).toEqual(NO_NUMBERS)
  })

  it('do not keep the numbers of a day for those of the week', async () => {
    fetchApiResponse.mockImplementationOnce(answers(ACTIVITY)).mockImplementation(FAILURES[0][1])
    const card = await open(PortalEngagementCard)

    await card.findAll('.wg-eng-toggle-btn')[1].trigger('click')
    await flushPromises()

    expect(numbers(card)).toEqual(NO_NUMBERS)
  })

  it('show the numbers of the button pressed last, whichever comes last', async () => {
    let ofTheDay
    fetchApiResponse
      .mockImplementationOnce(() => new Promise(resolve => (ofTheDay = resolve)))
      .mockImplementation(answers({ ...ACTIVITY, new_lists: 40 }))
    const card = await open(PortalEngagementCard)

    await card.findAll('.wg-eng-toggle-btn')[1].trigger('click')
    ofTheDay(await answers(ACTIVITY)())
    await flushPromises()

    expect(numbers(card)).toEqual(['40', '0', '5', '6'])
  })

  it('names its two buttons in the language of the reader', async () => {
    fetchApiResponse.mockImplementation(answers(ACTIVITY))
    const card = await open(PortalEngagementCard)

    expect(card.findAll('.wg-eng-toggle-btn').map(button => button.text())).toEqual([
      'dashboard.portalEngagement.day',
      'dashboard.portalEngagement.week',
    ])
  })

  it('say no event is scheduled when the server says so', async () => {
    fetchApiResponse.mockImplementation(answers({ items: [] }))
    const card = await open(PortalUpcomingEventsCard)
    expect(card.get('.wg-evt-empty').text()).toBe('dashboard.portalEvents.empty')
  })

  it.each(FAILURES)('say the events did not load when the server %s', async (_, failure) => {
    fetchApiResponse.mockImplementation(failure)
    const card = await open(PortalUpcomingEventsCard)
    expect(card.get('.wg-evt-empty').text()).toBe('common.apiError.loadFailed')
  })
})

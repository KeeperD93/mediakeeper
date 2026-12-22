/**
 * Getting in the cinema room, from the answers the server really sends (a status and a
 * `detail` code, see backend/tests/test_mk_events_room_door.py): only `fetch` is faked.
 */
import { afterEach, beforeEach, describe, it, expect, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { computed } from 'vue'
import { useCinemaRoomEntry } from '@/composables/portal/useCinemaRoomEntry'
import { usePresenceHeartbeat } from '@/composables/portal/usePresenceHeartbeat'

const NOW = new Date('2026-12-24T20:00:00Z')
const room = startsInMinutes => ({
  id: 3,
  scheduled_at: new Date(NOW.getTime() + startsInMinutes * 60_000).toISOString(),
  is_terminated: false,
})
const refusal = (status, detail) => ({ status, body: { detail } })
const OK = body => ({ status: 200, body })

// What the server answers, by the end of the address; the last answer of a list stays.
let answers
const calls = path => fetch.mock.calls.filter(([url]) => url.endsWith(path)).length
const fetch = vi.fn(async url => {
  const path = Object.keys(answers).find(end => url.endsWith(end))
  const queue = answers[path]
  const { status, body } = queue.length > 1 ? queue.shift() : queue[0]
  return new Response(JSON.stringify(body), { status })
})

let visibility
function show(state) {
  visibility = state
  document.dispatchEvent(new Event('visibilitychange'))
}

let entry
let turnedAway
let page
async function arrive() {
  turnedAway = vi.fn()
  page = mount({
    template: '<div />',
    setup() {
      entry = useCinemaRoomEntry(3, turnedAway)
      usePresenceHeartbeat(
        computed(() => (entry.seated.value ? 3 : null)),
        entry.turnAway,
      )
      return {}
    },
  })
  await entry.enter()
  await flushPromises()
}

beforeEach(() => {
  vi.useFakeTimers({ now: NOW })
  visibility = 'visible'
  vi.spyOn(document, 'visibilityState', 'get').mockImplementation(() => visibility)
  vi.stubGlobal('fetch', fetch)
  vi.spyOn(console, 'error').mockImplementation(() => {})
  fetch.mockReset()
  answers = {
    '/rooms/3/enter': [OK({ event: room(5) })],
    '/rooms/3/heartbeat': [OK({ ok: true })],
    '/rooms/3/leave': [OK({ ok: true })],
    '/rooms/3': [OK(room(5))],
  }
})
afterEach(() => {
  page.unmount()
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

describe('the door of the cinema room', () => {
  it('seats a member, and only then says they are there', async () => {
    await arrive()
    expect(entry.event.value.id).toBe(3)
    expect(entry.seated.value).toBe(true)

    await vi.advanceTimersByTimeAsync(5_000)
    expect(calls('/heartbeat')).toBe(1)
    page.unmount()
    expect(calls('/leave')).toBe(1)
  })

  it.each([
    [403, 'removed_user', 'removed_user'],
    [403, 'not_member', 'not_member'],
    [404, 'not_found', 'not_found'],
    [400, 'event_cancelled', 'event_cancelled'],
    [400, 'event_ended', 'event_ended'],
  ])('turns away on %i %s, without showing the room', async (status, code, reason) => {
    answers['/rooms/3/enter'] = [refusal(status, code)]
    await arrive()
    expect(turnedAway.mock.calls).toEqual([[reason]])
    expect(entry.event.value).toBeNull()

    await vi.advanceTimersByTimeAsync(60_000)
    page.unmount()
    expect(calls('/heartbeat') + calls('/leave')).toBe(0)
  })

  it('turns away from a private event closed to them between two answers', async () => {
    answers['/rooms/3/enter'] = [refusal(400, 'room_not_open')]
    answers['/rooms/3'] = [refusal(403, 'forbidden')]
    await arrive()
    expect(turnedAway.mock.calls).toEqual([['not_member']])
  })

  it('shows the room before the doors open, and seats as soon as they do', async () => {
    answers['/rooms/3/enter'] = [refusal(400, 'room_not_open')]
    answers['/rooms/3'] = [OK(room(20))]
    await arrive()
    expect(entry.event.value.id).toBe(3)
    expect(entry.seated.value).toBe(false)

    await vi.advanceTimersByTimeAsync(4 * 60_000 + 30_000)
    expect(entry.seated.value).toBe(false)
    expect(calls('/heartbeat')).toBe(0)

    answers['/rooms/3/enter'] = [OK({ event: room(20) })]
    await vi.advanceTimersByTimeAsync(30_000) // 15 minutes before the start
    expect(entry.seated.value).toBe(true)
  })

  // The device's clock says nothing sure: weeks early, an hour late or a day ahead of the
  // server, it asks once a minute, no more and no less.
  it.each([
    ['weeks before the doors', 60 * 24 * 40],
    ['an hour late', 15 + 60 + 5],
    ['a day ahead', -60 * 24],
  ])('asks once a minute with a clock %s', async (_, startsIn) => {
    answers['/rooms/3/enter'] = [refusal(400, 'room_not_open')]
    answers['/rooms/3'] = [OK(room(startsIn))]
    await arrive()
    await vi.advanceTimersByTimeAsync(5 * 60_000 + 1_000)
    expect(calls('/enter')).toBe(6)

    answers['/rooms/3/enter'] = [OK({ event: room(startsIn) })]
    await vi.advanceTimersByTimeAsync(60_000)
    expect(entry.seated.value).toBe(true)
  })

  it('leaves a page nobody looks at outside, until they are back', async () => {
    answers['/rooms/3/enter'] = [refusal(400, 'room_not_open'), OK({ event: room(16) })]
    answers['/rooms/3'] = [OK(room(16))]
    await arrive()
    show('hidden')
    await vi.advanceTimersByTimeAsync(10 * 60_000) // the doors have opened meanwhile
    expect(calls('/enter')).toBe(1)
    expect(calls('/heartbeat')).toBe(0)

    show('visible')
    await flushPromises()
    expect(entry.seated.value).toBe(true)
    expect(calls('/enter')).toBe(2)
  })

  it('tries as soon as the device wakes up, whatever its timer had left', async () => {
    answers['/rooms/3/enter'] = [refusal(400, 'room_not_open'), OK({ event: room(120) })]
    answers['/rooms/3'] = [OK(room(120))]
    await arrive()
    show('hidden')
    vi.setSystemTime(NOW.getTime() + 110 * 60_000) // asleep: the timers did not move
    show('visible')
    await flushPromises()
    expect(entry.seated.value).toBe(true)
  })

  it('waits for its reader too when it opens in a tab behind', async () => {
    show('hidden')
    const arriving = arrive()
    await vi.advanceTimersByTimeAsync(60_000)
    expect(calls('/enter')).toBe(0)
    expect(entry.loading.value).toBe(true)

    show('visible')
    await arriving
    expect(entry.seated.value).toBe(true)
  })

  it('looks at a full room from outside, and sits down once a place frees up', async () => {
    answers['/rooms/3/enter'] = [refusal(400, 'room_full')]
    await arrive()
    expect(entry.full.value).toBe(true)
    expect(entry.event.value.id).toBe(3)
    expect(entry.seated.value).toBe(false)
    expect(calls('/heartbeat')).toBe(0)

    answers['/rooms/3/enter'] = [OK({ event: room(5) })]
    await vi.advanceTimersByTimeAsync(60_000)
    expect(entry.seated.value).toBe(true)
    expect(entry.full.value).toBe(false)
  })

  it('says it failed when the server is down, and opens at the next try', async () => {
    answers['/rooms/3/enter'] = [refusal(502, undefined), OK({ event: room(5) })]
    await arrive()
    expect(entry.failed.value).toBe(true)
    expect(entry.loading.value).toBe(false)

    await entry.enter()
    expect(entry.failed.value).toBe(false)
    expect(entry.seated.value).toBe(true)
  })

  it('shows out a guest the host removes from their seat', async () => {
    answers['/rooms/3/heartbeat'] = [OK({ ok: true }), refusal(403, 'removed_user')]
    await arrive()
    await vi.advanceTimersByTimeAsync(5_000)
    expect(turnedAway).not.toHaveBeenCalled()
    await vi.advanceTimersByTimeAsync(5_000)
    expect(turnedAway.mock.calls).toEqual([['removed_user']])
    expect(entry.event.value).toBeNull()
    await vi.advanceTimersByTimeAsync(30_000)
    expect(calls('/heartbeat')).toBe(2)
  })

  it('shows everybody out of a cancelled event', async () => {
    answers['/rooms/3/heartbeat'] = [OK({ ok: true }), refusal(410, 'event_cancelled')]
    await arrive()
    await vi.advanceTimersByTimeAsync(10_000)
    expect(turnedAway.mock.calls).toEqual([['event_cancelled']])
    expect(entry.event.value).toBeNull()
  })

  it('puts nobody out of a marathon that outlasts the time limit', async () => {
    answers['/rooms/3/heartbeat'] = [OK({ ok: true }), refusal(410, 'event_ended')]
    await arrive()
    await vi.advanceTimersByTimeAsync(60_000)
    expect(turnedAway).not.toHaveBeenCalled()
    expect(entry.event.value.id).toBe(3)
  })

  it('puts nobody out of it either in a full room, where they follow without a seat', async () => {
    answers['/rooms/3/enter'] = [refusal(400, 'room_full'), refusal(400, 'event_ended')]
    await arrive()
    await vi.advanceTimersByTimeAsync(5 * 60_000)
    expect(turnedAway).not.toHaveBeenCalled()
    expect(entry.event.value.id).toBe(3)
    expect(calls('/enter')).toBe(2)
  })

  it('shows the visitor of a full room out of a cancelled event', async () => {
    answers['/rooms/3/enter'] = [refusal(400, 'room_full'), refusal(400, 'event_cancelled')]
    await arrive()
    await vi.advanceTimersByTimeAsync(60_000)
    expect(turnedAway.mock.calls).toEqual([['event_cancelled']])
  })

  it('turns away once, whatever the heartbeats refused together', async () => {
    await arrive()
    const refused = []
    fetch.mockImplementation(() => new Promise(resolve => refused.push(resolve)))
    show('visible') // one beat on the return to the front, one from the timer
    await vi.advanceTimersByTimeAsync(5_000)
    expect(refused).toHaveLength(2)
    refused.forEach(answer => answer(new Response('{"detail":"removed_user"}', { status: 403 })))
    await flushPromises()
    expect(turnedAway.mock.calls).toEqual([['removed_user']])
  })

  it('says nothing to someone who left before the refusal came', async () => {
    await arrive()
    let refuse
    fetch.mockImplementationOnce(() => new Promise(resolve => (refuse = resolve)))
    await vi.advanceTimersByTimeAsync(5_000)
    page.unmount()
    refuse(new Response('{"detail":"removed_user"}', { status: 403 }))
    await flushPromises()
    expect(turnedAway).not.toHaveBeenCalled()
  })

  it('frees the seat asked for by a tab closed before the answer', async () => {
    await arrive()
    window.dispatchEvent(new Event('beforeunload'))
    expect(calls('/leave')).toBe(1) // seated: said by the heartbeat alone
    page.unmount()
    fetch.mockClear()

    fetch.mockImplementationOnce(() => new Promise(() => {}))
    arrive()
    await flushPromises()
    window.dispatchEvent(new Event('beforeunload'))
    const [url, options] = fetch.mock.calls.at(-1)
    expect(url).toBe('/api/portal/events/rooms/3/leave')
    expect(options).toMatchObject({ method: 'POST', keepalive: true })
  })

  it('frees the seat given to someone who left meanwhile', async () => {
    let answer
    fetch.mockImplementationOnce(() => new Promise(resolve => (answer = resolve)))
    turnedAway = vi.fn()
    page = mount({
      template: '<div />',
      setup: () => ((entry = useCinemaRoomEntry(3, turnedAway)), {}),
    })
    const entering = entry.enter()
    await flushPromises()
    page.unmount()
    answer(new Response(JSON.stringify({ event: room(5) }), { status: 200 }))
    await entering
    expect(calls('/leave')).toBe(1)
    expect(entry.seated.value).toBe(false)
  })
})

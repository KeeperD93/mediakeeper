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
  vi.stubGlobal('fetch', fetch)
  vi.spyOn(console, 'error').mockImplementation(() => {})
  fetch.mockClear()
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
    answers['/rooms/3/enter'] = [refusal(400, 'room_not_open'), OK({ event: room(20) })]
    answers['/rooms/3'] = [OK(room(20))]
    await arrive()
    expect(entry.event.value.id).toBe(3)
    expect(entry.seated.value).toBe(false)

    await vi.advanceTimersByTimeAsync(4 * 60_000)
    expect(entry.seated.value).toBe(false)
    expect(calls('/heartbeat')).toBe(0)

    await vi.advanceTimersByTimeAsync(61_000) // 15 minutes before the start
    expect(entry.seated.value).toBe(true)
    expect(calls('/enter')).toBe(2)
  })

  it('waits calmly for an event weeks away', async () => {
    answers['/rooms/3/enter'] = [refusal(400, 'room_not_open')]
    answers['/rooms/3'] = [OK(room(60 * 24 * 40))]
    await arrive()
    await vi.advanceTimersByTimeAsync(30 * 60_000)
    expect(calls('/enter')).toBe(1)
  })

  it('shows a full room without a seat, and does not insist', async () => {
    answers['/rooms/3/enter'] = [refusal(400, 'room_full')]
    await arrive()
    expect(entry.event.value.id).toBe(3)
    await vi.advanceTimersByTimeAsync(10 * 60_000)
    expect(entry.seated.value).toBe(false)
    expect(calls('/enter')).toBe(1)
    expect(calls('/heartbeat')).toBe(0)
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

  it('frees the seat given to someone who left meanwhile', async () => {
    let answer
    fetch.mockImplementationOnce(() => new Promise(resolve => (answer = resolve)))
    turnedAway = vi.fn()
    page = mount({
      template: '<div />',
      setup: () => ((entry = useCinemaRoomEntry(3, turnedAway)), {}),
    })
    const entering = entry.enter()
    page.unmount()
    answer(new Response(JSON.stringify({ event: room(5) }), { status: 200 }))
    await entering
    expect(calls('/leave')).toBe(1)
    expect(entry.seated.value).toBe(false)
  })
})

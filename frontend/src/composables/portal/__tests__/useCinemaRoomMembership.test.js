/** The seats of the cinema room: who has just come in is seen at the next look at who is there. */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import { nextTick, ref } from 'vue'
import { useCinemaRoomMembership } from '@/composables/portal/useCinemaRoomMembership'

const seat = (user_id, more) => ({
  user_id,
  seat_index: user_id,
  is_currently_in_room: true,
  user_step: 0,
  ...more,
})
const here = (...ids) => ({
  participants: [],
  presence: ids.map(user_id => ({ user_id, is_currently_in_room: true })),
})

let room, event, progress, getOne

beforeEach(() => {
  vi.useFakeTimers()
  event = ref({ invitations: [seat(1)] })
  progress = ref(null)
  getOne = vi.fn(async () => ({ invitations: [seat(1), seat(2)] }))
  room = mount({
    setup() {
      useCinemaRoomMembership({ event, eventId: 7, getOne, marathonProgress: { progress } }).start()
      return () => null
    },
  })
})
afterEach(() => {
  room.unmount()
  vi.useRealTimers()
})

async function look(payload) {
  progress.value = payload
  await nextTick()
  await vi.advanceTimersByTimeAsync(0)
}
// As the seats of the room pick them.
const seated = () =>
  event.value.invitations
    .filter(one => one.seat_index != null && one.is_currently_in_room)
    .map(one => one.user_id)

describe('useCinemaRoomMembership', () => {
  it('seats a newcomer at once, without waiting for the next full reading', async () => {
    await look(here(1, 2))
    expect(getOne).toHaveBeenCalledExactlyOnceWith(7)
    expect(seated()).toEqual([1, 2])
  })

  it('seats at once somebody invited, whose seat is given on the way in', async () => {
    event.value.invitations = [seat(1), seat(2, { seat_index: null, is_currently_in_room: false })]
    await look(here(1, 2))
    expect(getOne).toHaveBeenCalledTimes(1)
    expect(seated()).toEqual([1, 2])

    await look(here(1, 2))
    expect(getOne).toHaveBeenCalledTimes(1)
  })

  it('asks nothing more while everybody there is known', async () => {
    await look(here(1))
    await look({ participants: [], presence: [{ user_id: 2, is_currently_in_room: false }] })
    expect(getOne).not.toHaveBeenCalled()
  })

  it('asks once for somebody the event does not name, then leaves it to the next reading', async () => {
    await look(here(1, 9))
    await look(here(1, 9))
    await look(here(1, 9))
    expect(getOne).toHaveBeenCalledTimes(1)

    await vi.advanceTimersByTimeAsync(15_000)
    expect(getOne).toHaveBeenCalledTimes(2)
  })

  it('asks again for the same person gone and come back', async () => {
    getOne.mockResolvedValue(null) // the server does not answer
    await look(here(1, 2))
    await look(here(1))
    await look(here(1, 2))
    expect(getOne).toHaveBeenCalledTimes(2)
  })

  it('keeps what is known of the others when a newcomer is seated', async () => {
    event.value.invitations = [seat(1, { user_step: 2 })]
    await look(here(1, 2))
    expect(event.value.invitations[0]).toMatchObject({ user_id: 1, user_step: 2 })
  })
})

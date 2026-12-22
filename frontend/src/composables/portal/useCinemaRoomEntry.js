import { onBeforeUnmount, ref } from 'vue'
import { useRooms } from '@/composables/portal/useRooms'
import { EVENT_ERROR, ROOM_OPEN_BEFORE_MS } from '@/constants/events'

// Whoever gets one of these has no place in the room: the reason to give, by the
// server's code (a private event no longer open to them answers "forbidden").
const TURNED_AWAY = {
  [EVENT_ERROR.ENDED]: EVENT_ERROR.ENDED,
  [EVENT_ERROR.FORBIDDEN]: EVENT_ERROR.NOT_MEMBER,
  [EVENT_ERROR.NOT_FOUND]: EVENT_ERROR.NOT_FOUND,
  [EVENT_ERROR.NOT_MEMBER]: EVENT_ERROR.NOT_MEMBER,
  [EVENT_ERROR.REMOVED]: EVENT_ERROR.REMOVED,
}
const NO_SEAT_YET = [EVENT_ERROR.ROOM_NOT_OPEN, EVENT_ERROR.ROOM_FULL]

// Between two tries, when this device's clock runs ahead of the server's.
const TRY_AGAIN_MS = 15_000
const LONGEST_WAIT_MS = 60 * 60 * 1000

/**
 * Cinema room — getting in. A member is seated by the server; one who comes before the
 * doors open sees the room, and gets their seat as soon as they do. Only who is `seated`
 * is announced to the others. `onTurnedAway(reason)`: this member has no place here.
 */
export function useCinemaRoomEntry(eventId, onTurnedAway) {
  const { enterRoom, getOne, leaveRoom } = useRooms()

  const event = ref(null)
  const seated = ref(false)
  const loading = ref(true)
  const failed = ref(false)

  let timer = null
  let gone = false

  async function seatOrLook() {
    try {
      return { room: (await enterRoom(eventId)).event, hasSeat: true }
    } catch (err) {
      if (!NO_SEAT_YET.includes(err.message)) throw err
      return {
        room: event.value ?? (await getOne(eventId)),
        early: err.message === EVENT_ERROR.ROOM_NOT_OPEN,
      }
    }
  }

  function tryAgainLater() {
    const doors = new Date(event.value.scheduled_at).getTime() - ROOM_OPEN_BEFORE_MS
    const wait = Math.min(Math.max(doors - Date.now(), TRY_AGAIN_MS), LONGEST_WAIT_MS)
    timer = setTimeout(enter, wait)
  }

  function turnAway(code) {
    clearTimeout(timer)
    seated.value = false
    event.value = null
    onTurnedAway(TURNED_AWAY[code])
  }

  async function enter() {
    failed.value = false
    loading.value = !event.value
    try {
      const { room, hasSeat = false, early = false } = await seatOrLook()
      if (gone) {
        // Left while the seat was being given: nobody is to see them in it.
        if (hasSeat) leaveRoom(eventId).catch(() => {})
        return
      }
      if (room.is_terminated) return turnAway(EVENT_ERROR.ENDED)
      event.value = room
      seated.value = hasSeat
      if (early) tryAgainLater()
    } catch (err) {
      if (gone) return
      if (TURNED_AWAY[err.message]) return turnAway(err.message)
      console.error('[useCinemaRoomEntry.enter]', err)
      if (event.value) tryAgainLater()
      else failed.value = true
    } finally {
      loading.value = false
    }
  }

  onBeforeUnmount(() => {
    gone = true
    clearTimeout(timer)
  })

  return { event, seated, loading, failed, enter, turnAway }
}

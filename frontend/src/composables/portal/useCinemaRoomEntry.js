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

// The longest wait between two tries: this device may wake from sleep, or be late.
const MINUTE_MS = 60_000
// Around the opening, when this device's clock runs a little ahead of the server's.
const TRY_AGAIN_MS = 15_000

const isInFront = () => document.visibilityState !== 'hidden'

/**
 * Cinema room — getting in. A member is seated by the server; one who comes before the
 * doors open sees the room, and gets their seat as soon as they do. Only who is `seated`
 * is announced to the others. `onTurnedAway(reason)`: this member has no place here.
 *
 * Nobody is seated behind their back: a page left open in a hidden tab waits for its
 * reader, who would otherwise pass for present and miss the reminder of the opening.
 */
export function useCinemaRoomEntry(eventId, onTurnedAway) {
  const { enterRoom, getOne, leaveRoom } = useRooms()

  const event = ref(null)
  const seated = ref(false)
  const loading = ref(true)
  const failed = ref(false)

  let timer = null
  let backInFront = null
  let gone = false

  function onVisibility() {
    if (!isInFront()) return
    backInFront?.()
    // Back from another tab or from sleep, the timer may be late: try at once.
    if (timer) enter()
  }
  document.addEventListener('visibilitychange', onVisibility)

  const inFront = () =>
    isInFront() ? Promise.resolve() : new Promise(resolve => (backInFront = resolve))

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
    const left = doors - Date.now()
    if (left > 0) timer = setTimeout(enter, Math.min(left, MINUTE_MS))
    else timer = setTimeout(enter, left > -MINUTE_MS ? TRY_AGAIN_MS : MINUTE_MS)
  }

  function turnAway(code) {
    clearTimeout(timer)
    seated.value = false
    event.value = null
    onTurnedAway(TURNED_AWAY[code])
  }

  async function enter() {
    clearTimeout(timer)
    timer = null
    failed.value = false
    loading.value = !event.value
    await inFront()
    if (gone) return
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
    document.removeEventListener('visibilitychange', onVisibility)
    backInFront?.()
  })

  return { event, seated, loading, failed, enter, turnAway }
}

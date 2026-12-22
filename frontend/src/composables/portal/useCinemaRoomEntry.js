import { onBeforeUnmount, ref } from 'vue'
import { useRooms } from '@/composables/portal/useRooms'
import { EVENT_ERROR, ROOM_OPEN_BEFORE_MS } from '@/constants/events'
import { leaveRoomOnClose } from '@/utils/portal/leaveRoomOnClose'

// Whoever gets one of these has no place in the room: the reason to give, by the
// server's code (a private event no longer open to them answers "forbidden").
const TURNED_AWAY = {
  [EVENT_ERROR.CANCELLED]: EVENT_ERROR.CANCELLED,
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
 * doors open, or finds it `full`, sees the room and gets their seat as soon as there is
 * one. Only who is `seated` is announced to the others. `onTurnedAway(reason)`, called
 * once: this member has no place here.
 *
 * Nobody is seated behind their back: a page left open in a hidden tab waits for its
 * reader, who would otherwise pass for present and miss the reminder of the opening.
 */
export function useCinemaRoomEntry(eventId, onTurnedAway) {
  const { enterRoom, getOne, leaveRoom } = useRooms()

  const event = ref(null)
  const seated = ref(false)
  const full = ref(false)
  const loading = ref(true)
  const failed = ref(false)

  let timer = null
  let backInFront = null
  let entering = false
  let gone = false

  function onVisibility() {
    if (!isInFront()) return
    backInFront?.()
    // Back from another tab or from sleep, the timer may be late: try at once.
    if (timer) enter()
  }
  document.addEventListener('visibilitychange', onVisibility)

  // The answer may give a seat to a tab already closed: nobody is to see them in it.
  function onClose() {
    if (entering) leaveRoomOnClose(eventId)
  }
  window.addEventListener('beforeunload', onClose)

  const inFront = () =>
    isInFront() ? Promise.resolve() : new Promise(resolve => (backInFront = resolve))

  async function seatOrLook() {
    try {
      return { room: (await enterRoom(eventId)).event, hasSeat: true }
    } catch (err) {
      if (!NO_SEAT_YET.includes(err.message)) throw err
      return {
        room: event.value ?? (await getOne(eventId)),
        isFull: err.message === EVENT_ERROR.ROOM_FULL,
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
    // Two heartbeats may be refused together, or one after the page was left.
    if (gone) return
    gone = true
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
      entering = true
      const { room, hasSeat = false, isFull = false } = await seatOrLook()
      if (gone) {
        // Left while the seat was being given: nobody is to see them in it.
        if (hasSeat) leaveRoom(eventId).catch(() => {})
        return
      }
      if (room.is_terminated) return turnAway(EVENT_ERROR.ENDED)
      event.value = room
      seated.value = hasSeat
      full.value = isFull
      if (!hasSeat) tryAgainLater()
    } catch (err) {
      if (gone) return
      // Whoever follows without a seat stays too: the time limit only ends their wait.
      if (full.value && err.message === EVENT_ERROR.ENDED) return
      if (TURNED_AWAY[err.message]) return turnAway(err.message)
      console.error('[useCinemaRoomEntry.enter]', err)
      if (event.value) tryAgainLater()
      else failed.value = true
    } finally {
      entering = false
      loading.value = false
    }
  }

  onBeforeUnmount(() => {
    gone = true
    clearTimeout(timer)
    document.removeEventListener('visibilitychange', onVisibility)
    window.removeEventListener('beforeunload', onClose)
    backInFront?.()
  })

  return { event, seated, full, loading, failed, enter, turnAway }
}

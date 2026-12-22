import { onBeforeUnmount, onMounted } from 'vue'
import { useRooms } from '@/composables/portal/useRooms'
import { EVENT_ERROR } from '@/constants/events'
import { leaveRoomOnClose } from '@/utils/portal/leaveRoomOnClose'

const HEARTBEAT_INTERVAL_MS = 5_000
// Who gets one of these while seated is shown out. Not `event_ended`: the time limit of
// an event may fall in the middle of a marathon, and nobody is put out of that.
const SHOWN_OUT = [EVENT_ERROR.CANCELLED, EVENT_ERROR.NOT_MEMBER, EVENT_ERROR.REMOVED]

/**
 * Cinema room presence heartbeat. While mounted and `eventIdRef` holds an
 * id, pings the backend every 5 s so peers see the seated avatar; one no
 * longer welcome is handed to `onShownOut(code)`. On tear-down, fires a
 * best-effort ``/leave`` so the seat row keeps its ``seat_index`` but
 * the avatar disappears immediately.
 *
 * Three exit paths are handled:
 *
 *   1. Normal unmount (router change, leave button) — synchronous
 *      ``leaveRoom()`` through the regular client so the JWT cookie
 *      and CSRF header come along.
 *   2. ``beforeunload`` (tab close, hard refresh) — ``leaveRoomOnClose``,
 *      a request that survives the page tear-down.
 *   3. Worst case (browser kills the keepalive request, network
 *      glitch) — the backend's 15 s presence window expires anyway and
 *      peers see the avatar fade. The seat itself stays reserved.
 */
export function usePresenceHeartbeat(eventIdRef, onShownOut) {
  const { heartbeat, leaveRoom } = useRooms()

  let timer = null

  function _currentEventId() {
    const v = eventIdRef?.value
    return typeof v === 'number' && Number.isFinite(v) ? v : null
  }

  async function _tick() {
    const id = _currentEventId()
    if (!id) return
    try {
      await heartbeat(id)
    } catch (err) {
      // Anything else is a glitch: the next tick retries.
      if (SHOWN_OUT.includes(err.message)) onShownOut(err.message)
    }
  }

  function _onBeforeUnload() {
    const id = _currentEventId()
    if (id) leaveRoomOnClose(id)
  }

  function _onVisible() {
    // A backgrounded tab throttles the 5 s interval, so last_seen_at can
    // lapse past the 15 s window and peers see the avatar drop. Re-stamp
    // immediately on refocus so presence does not flap on tab switches.
    if (typeof document !== 'undefined' && document.visibilityState === 'visible') {
      _tick()
    }
  }

  onMounted(() => {
    _tick()
    timer = setInterval(_tick, HEARTBEAT_INTERVAL_MS)
    if (typeof window !== 'undefined') {
      window.addEventListener('beforeunload', _onBeforeUnload)
    }
    if (typeof document !== 'undefined') {
      document.addEventListener('visibilitychange', _onVisible)
    }
  })

  onBeforeUnmount(() => {
    if (timer) {
      clearInterval(timer)
      timer = null
    }
    if (typeof window !== 'undefined') {
      window.removeEventListener('beforeunload', _onBeforeUnload)
    }
    if (typeof document !== 'undefined') {
      document.removeEventListener('visibilitychange', _onVisible)
    }
    const id = _currentEventId()
    if (id) leaveRoom(id).catch(() => {})
  })
}

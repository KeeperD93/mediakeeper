import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { YEAR_SCENE_MS } from '@/constants/yearInReview'

const KEY_MOVES = {
  ArrowDown: 1,
  ArrowRight: 1,
  PageDown: 1,
  ArrowUp: -1,
  ArrowLeft: -1,
  PageUp: -1,
}
// A turn of the wheel moves one scene, however long it goes on.
const WHEEL_PAUSE_MS = 820
const WHEEL_LEAST = 8
const COASTING_MS = 120
// From there on, a finger is dragging the scene; past the second one, it leaves it.
const DRAG_FROM = 6
const DRAG_TO_LEAVE = 60
const DRAG_GIVES = 0.5

/**
 * One scene at a time among `count` of them: by finger, wheel, keyboard or by itself.
 * `at` is the one on stage and `way` where it came from (1 onwards, -1 back). `listeners`
 * and `onWheel` go on the stage itself, `stageRef`: a window opened over it keeps its own
 * wheel, and its own keys.
 *
 * A finger that goes sideways is left to what is under it, and any finger to what says
 * `data-own`.
 */
export function useYearStage(count, stageRef) {
  const at = ref(0)
  const way = ref(1)
  const playing = ref(false)
  const drag = ref(0)
  const isLast = computed(() => at.value === count.value - 1)

  let timer = 0
  function plan() {
    clearTimeout(timer)
    if (playing.value && !document.hidden) timer = setTimeout(playOn, YEAR_SCENE_MS)
  }
  function playOn() {
    if (isLast.value) pause()
    else goTo(at.value + 1)
  }
  function pause() {
    playing.value = false
    clearTimeout(timer)
  }
  function togglePlay() {
    if (playing.value) return pause()
    playing.value = true
    // Nothing is left to play after the last one: from the start again.
    if (isLast.value) goTo(0)
    else plan()
  }

  function goTo(scene) {
    const next = Math.max(0, Math.min(count.value - 1, scene))
    if (next !== at.value) {
      way.value = next > at.value ? 1 : -1
      at.value = next
    }
    plan()
  }
  const move = by => goTo(at.value + by)

  /** On the document: the button just pressed can be gone, and the focus with it. */
  function onKeydown(event) {
    const held = document.activeElement
    if (held !== document.body && !stageRef.value?.contains(held)) return
    if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return
    const to = { Home: 0, End: count.value - 1 }[event.key]
    const by = KEY_MOVES[event.key]
    if (to === undefined && !by) return
    event.preventDefault()
    if (by) move(by)
    else goTo(to)
  }

  let openAgainAt = 0
  let lastTurn = { at: 0, size: 0 }
  function onWheel(event) {
    // The browser's own zoom.
    if (event.ctrlKey) return
    event.preventDefault()
    const now = performance.now()
    const size = Math.abs(event.deltaY)
    // A trackpad goes on by itself after the fingers left, slower and slower.
    const coasting = now - lastTurn.at < COASTING_MS && size < lastTurn.size
    lastTurn = { at: now, size }
    if (now < openAgainAt || coasting || size < WHEEL_LEAST) return
    openAgainAt = now + WHEEL_PAUSE_MS
    move(Math.sign(event.deltaY))
  }

  let finger = null
  function onPointerdown(event) {
    if (!event.isPrimary || event.button > 0 || event.target.closest('[data-own]')) return
    finger = { id: event.pointerId, x: event.clientX, y: event.clientY, dragging: false }
  }
  function onPointermove(event) {
    if (finger?.id !== event.pointerId) return
    const x = event.clientX - finger.x
    const y = event.clientY - finger.y
    if (!finger.dragging) {
      if (Math.max(Math.abs(x), Math.abs(y)) <= DRAG_FROM) return
      if (Math.abs(x) > Math.abs(y)) {
        finger = null
        return
      }
      finger.dragging = true
      // From now on the finger is the stage's: lifted over a button, it presses nothing.
      event.currentTarget.setPointerCapture(event.pointerId)
    }
    drag.value = y * DRAG_GIVES
  }
  function onPointerup(event) {
    if (finger?.id !== event.pointerId) return
    const y = event.clientY - finger.y
    const left = finger.dragging && Math.abs(y) > DRAG_TO_LEAVE
    finger = null
    drag.value = 0
    if (left) move(-Math.sign(y))
  }
  function onPointercancel() {
    finger = null
    drag.value = 0
  }

  // A scene nobody sees does not go by: it has its whole time again on the way back.
  onMounted(() => {
    document.addEventListener('keydown', onKeydown)
    document.addEventListener('visibilitychange', plan)
  })
  onBeforeUnmount(() => {
    document.removeEventListener('keydown', onKeydown)
    document.removeEventListener('visibilitychange', plan)
    clearTimeout(timer)
  })

  const listeners = {
    pointerdown: onPointerdown,
    pointermove: onPointermove,
    pointerup: onPointerup,
    pointercancel: onPointercancel,
  }
  return { at, way, playing, drag, isLast, goTo, move, togglePlay, pause, listeners, onWheel }
}

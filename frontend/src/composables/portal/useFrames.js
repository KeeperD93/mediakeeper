import { onBeforeUnmount, watch } from 'vue'

const STEP_MS = 1000 / 60
// After a freeze, the motion goes on from where it was instead of leaping ahead.
const MOST_STEPS = 4

/**
 * Calls `draw(now, steps)` on each frame for as long as `running` is true. `steps` is how
 * many sixtieths of a second went by, so that a motion goes as fast on a screen of 120
 * frames a second as on one of 60. The browser gives no frame to a hidden tab.
 */
export function useFrames(draw, running) {
  let id = 0
  let last = 0
  let owed = 0

  function frame(now) {
    id = requestAnimationFrame(frame)
    owed += last ? (now - last) / STEP_MS : 1
    last = now
    const steps = Math.min(MOST_STEPS, Math.floor(owed))
    owed = Math.min(owed - steps, 1)
    draw(now, steps)
  }
  function stop() {
    cancelAnimationFrame(id)
    id = last = owed = 0
  }

  watch(
    running,
    on => {
      stop()
      if (on) id = requestAnimationFrame(frame)
    },
    { immediate: true, flush: 'post' },
  )
  onBeforeUnmount(stop)
}

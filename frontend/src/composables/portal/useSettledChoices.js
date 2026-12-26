import { onBeforeUnmount, onMounted } from 'vue'
import { POLL_SETTLE_MS } from '@/constants/polls'

const SENDS = '.ppl-chip, [type="submit"]'

/**
 * No answer leaves by accident. The window opens by itself, the choices take the place of the
 * votes, a text folds above: a tap on its way was meant for what stood there before.
 *
 * `rootRef` holds the polls, and gets the listeners. `noteMove` is for what comes up in the
 * same room, which the size of the window does not tell.
 */
export function useSettledChoices(rootRef) {
  let settledAt = Infinity
  let early = false
  let observer = null

  const isEarly = event => event.timeStamp < settledAt

  /** From the first frame that shows it: a slow phone takes a while to draw one. */
  function noteMove() {
    settledAt = Infinity
    requestAnimationFrame(() =>
      requestAnimationFrame(shownAt => (settledAt = shownAt + POLL_SETTLE_MS)),
    )
  }

  /** A press counts from its start, however slowly it ends. A key held since before repeats. */
  function notePress(event) {
    early = isEarly(event) || (event.repeat && event.key === 'Enter')
  }

  function dropEarly(event) {
    // A screen reader clicks without a press.
    const dropped = early || isEarly(event)
    early = false
    if (!dropped || !event.target.closest(SENDS)) return
    event.preventDefault()
    event.stopPropagation()
  }

  onMounted(() => {
    observer = new ResizeObserver(noteMove)
    observer.observe(rootRef.value.parentElement)
  })
  onBeforeUnmount(() => observer.disconnect())

  return { noteMove, notePress, dropEarly }
}

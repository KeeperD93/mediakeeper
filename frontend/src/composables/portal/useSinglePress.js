import { onBeforeUnmount } from 'vue'
import { NEWS_DOUBLE_PRESS_MS } from '@/constants/newsActivity'

/** A finger does not come down twice on the very same point. */
const SAME_PLACE_PX = 30
/** A mouse counts its clicks, slower than that for some: none is waited for longer. */
const FORGET_MS = 1500

/**
 * A double click, or a double tap, counts for one. What the first half opens or folds moves the page under
 * the second one, which would fall on whatever came there: it goes to nothing. ``pressed`` is called with the
 * first one; the keyboard, whose clicks are at no place (`detail` is 0), presses each key on purpose.
 */
export function useSinglePress() {
  let last = null
  let timer = null

  const isSecond = ({ detail, clientX, clientY, timeStamp }) =>
    Math.hypot(clientX - last.x, clientY - last.y) <= SAME_PLACE_PX &&
    (detail > 1 || timeStamp - last.at < NEWS_DOUBLE_PRESS_MS)

  function drop(event) {
    if (!event.detail || !isSecond(event)) return
    last.at = event.timeStamp
    event.preventDefault()
    event.stopPropagation()
  }

  function stop() {
    clearTimeout(timer)
    window.removeEventListener('click', drop, true)
  }

  function pressed({ detail, clientX, clientY, timeStamp }) {
    if (!detail) return
    last = { x: clientX, y: clientY, at: timeStamp }
    stop()
    window.addEventListener('click', drop, true)
    timer = setTimeout(stop, FORGET_MS)
  }
  onBeforeUnmount(stop)

  return pressed
}

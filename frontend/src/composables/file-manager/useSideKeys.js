/** The left and right arrows, from anywhere in a window: to what comes before, or after. */
import { onMounted, onUnmounted } from 'vue'

const STEPS = Object.freeze({ ArrowLeft: -1, ArrowRight: 1 })

export function useSideKeys(go) {
  function onKeydown(event) {
    const by = STEPS[event.key]
    if (!by || event.altKey || event.ctrlKey || event.metaKey) return
    event.preventDefault()
    // Held down, it would ask for every one on the way.
    if (!event.repeat) go(by)
  }
  onMounted(() => document.addEventListener('keydown', onKeydown))
  onUnmounted(() => document.removeEventListener('keydown', onKeydown))
}

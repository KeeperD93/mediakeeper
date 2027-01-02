/** The rest of a long list is drawn as its end comes near. */
import { nextTick, onBeforeUnmount, watch } from 'vue'

/** ``end``: the element after the last line drawn. ``drawMore`` adds lines to ``shown``. */
export function useEndless(end, shown, drawMore) {
  const watcher = new IntersectionObserver(([entry]) => entry.isIntersecting && drawMore(), {
    rootMargin: '600px',
  })
  watch(end, element => {
    watcher.disconnect()
    if (element) watcher.observe(element)
  })
  watch(shown, async () => {
    // Still in sight once drawn: nothing crosses the edge again to ask for more.
    await nextTick()
    if (end.value) {
      watcher.unobserve(end.value)
      watcher.observe(end.value)
    }
  })
  onBeforeUnmount(() => watcher.disconnect())
}

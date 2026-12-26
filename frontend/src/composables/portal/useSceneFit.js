import { onBeforeUnmount, onMounted, ref } from 'vue'

// Up to there, a scene is drawn at the size it was made for.
const WIDE = 1500
const WIDTH_TAKEN = 0.84
// A scene that grows leaves some air above and below.
const HEIGHT_TAKEN = 0.93
const LARGEST = 1.9
// The width at which the largest is reached: past it, a scene goes on growing with the screen.
const LARGEST_FROM = 2560

/**
 * The scale of a scene: smaller when it is taller than the room between the two bars,
 * larger on a wide screen, where it would be lost in the middle. `growing` is false for one
 * that already follows the screen by itself.
 */
export function useSceneFit(sceneRef, bodyRef, { growing = true } = {}) {
  const fit = ref(1)
  let observer = null

  function measure() {
    const scene = sceneRef.value
    const body = bodyRef.value
    if (!scene || !body?.offsetHeight) return
    const { paddingTop, paddingBottom } = getComputedStyle(scene)
    const room = scene.clientHeight - parseFloat(paddingTop) - parseFloat(paddingBottom)
    const width = scene.clientWidth
    const wanted =
      growing && width > WIDE
        ? Math.min(
            (width * WIDTH_TAKEN) / body.offsetWidth,
            LARGEST * Math.max(1, width / LARGEST_FROM),
          )
        : 1
    const tallest = room / body.offsetHeight
    fit.value = Math.min(tallest, Math.max(1, Math.min(tallest * HEIGHT_TAKEN, wanted)))
  }

  onMounted(() => {
    measure()
    // jsdom (unit tests) has none.
    if (typeof ResizeObserver === 'undefined') return
    observer = new ResizeObserver(measure)
    observer.observe(sceneRef.value)
    observer.observe(bodyRef.value)
  })
  onBeforeUnmount(() => observer?.disconnect())

  return fit
}

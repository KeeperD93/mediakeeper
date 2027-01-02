/** Lines ticked by drawing a rectangle over them, from beside them or below. */
import { onBeforeUnmount, ref } from 'vue'
import { rootZoom } from '@/utils/zoom'
import { useFileManager } from './useFileManager'

/** Shorter than this, it was a click. */
const DRAWN_PX = 5
/** How near the edge of the list it scrolls, and by how much each time. */
const EDGE_PX = 24
const STEP_PX = 14

export function useRectangle(list) {
  const { shown, ticked, setTicked } = useFileManager()
  const box = ref(null)
  let from = null
  let mouse = null
  let frame = null

  // On the screen, the pages of the administration are drawn smaller than what they say.
  const scrolled = () => list.value.scrollTop * rootZoom()

  function start(event) {
    if (event.button !== 0 || event.target.closest('.fm-line, .fm-other, button, input')) return
    // On the scroll bar, it is the list that is moved.
    if (event.target === list.value && event.offsetX > list.value.clientWidth) return
    const isAdded = event.ctrlKey || event.metaKey || event.shiftKey
    from = {
      x: event.clientX,
      y: event.clientY + scrolled(),
      kept: isAdded ? [...ticked.value] : [],
    }
    mouse = event
    list.value.setPointerCapture(event.pointerId)
  }
  function move(event) {
    if (!from) return
    mouse = event
    frame ??= requestAnimationFrame(draw)
  }

  function draw() {
    frame = null
    if (!from) return
    const edge = list.value.getBoundingClientRect()
    if (mouse.clientY > edge.bottom - EDGE_PX) list.value.scrollTop += STEP_PX
    else if (mouse.clientY < edge.top + EDGE_PX) list.value.scrollTop -= STEP_PX
    const y = from.y - scrolled()
    const [top, bottom] = [Math.min(y, mouse.clientY), Math.max(y, mouse.clientY)]
    const [left, right] = [Math.min(from.x, mouse.clientX), Math.max(from.x, mouse.clientX)]
    if (!box.value && bottom - top < DRAWN_PX) return
    const zoom = rootZoom()
    const inside = Math.max(top, edge.top)
    box.value = {
      left: `${left / zoom}px`,
      top: `${inside / zoom}px`,
      width: `${(right - left) / zoom}px`,
      height: `${Math.max(0, Math.min(bottom, edge.bottom) - inside) / zoom}px`,
    }
    const touched = [...list.value.querySelectorAll('.fm-line')].flatMap((element, i) => {
      const line = element.getBoundingClientRect()
      return line.top < bottom && line.bottom > top ? [shown.value[i].path] : []
    })
    setTicked([...from.kept, ...touched])
    // Held still near the edge, the list goes on.
    if (mouse.clientY > edge.bottom - EDGE_PX || mouse.clientY < edge.top + EDGE_PX)
      frame = requestAnimationFrame(draw)
  }

  function stop() {
    cancelAnimationFrame(frame)
    frame = from = box.value = null
  }
  onBeforeUnmount(stop)

  return { box, start, move, stop }
}

/** The keys of the list: from a line to the next, opened, ticked. One line at a time takes the Tab key. */
import { nextTick, ref, watch } from 'vue'
import { useFileManager } from './useFileManager'

const PAGE = 15
const STEPS = Object.freeze({
  ArrowDown: 1,
  ArrowUp: -1,
  PageDown: PAGE,
  PageUp: -PAGE,
  Home: -Infinity,
  End: Infinity,
})

/** ``list``: the element that holds the lines. ``open``, ``edit`` and ``tell`` are done by it, to one of them. */
export function useListKeys(list, { open, edit, tell }) {
  const { spot, filter, hidesSettled, lines, shown, showMore } = useFileManager()
  const { ticked, tick, tickAll, untick, climb } = useFileManager()
  const stop = ref(0)
  watch([spot, filter, hidesSettled], () => (stop.value = 0))

  async function focusLine(i) {
    const at = Math.max(0, Math.min(i, lines.value.length - 1))
    while (at >= shown.value.length) showMore()
    await nextTick()
    stop.value = at
    list.value?.querySelectorAll('.fm-line')[at]?.focus()
  }
  async function goBy(by, isRange) {
    const start = lines.value[stop.value].path
    if (isRange && !ticked.value.has(start)) tick(start)
    await focusLine(stop.value + by)
    if (isRange) tick(lines.value[stop.value].path, { isRange: true })
  }

  function onKeydown(event) {
    // In the name of a file, a key writes.
    if (event.target.closest('input') || event.altKey) return
    const isCtrl = event.ctrlKey || event.metaKey
    const line = lines.value[stop.value]
    let act
    if (event.key in STEPS) act = () => goBy(STEPS[event.key], event.shiftKey)
    else if (event.key === ' ') act = () => tick(line.path, { isRange: event.shiftKey })
    else if (event.key === 'Enter') act = () => open(line)
    else if (event.key === 'Escape' && ticked.value.size) act = untick
    else if (event.key === 'F2') act = () => edit(stop.value)
    else if (event.key === 'Backspace') act = climb
    else if (isCtrl && event.key.toLowerCase() === 'a') act = tickAll
    else if (!isCtrl && event.key.toLowerCase() === 'i') act = () => tell(line)
    if (!act) return
    event.preventDefault()
    event.stopPropagation()
    act()
  }

  return { stop, focusLine, onKeydown }
}

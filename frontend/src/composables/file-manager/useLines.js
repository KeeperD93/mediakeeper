/** The lines of the list: filtered, sorted, and those that are ticked. */
import { computed, ref, watch } from 'vue'
import { FILE_TYPE } from '@/constants/mediaManager'
import { LINES_AT_ONCE, SORT } from '@/constants/fileManager'

/** A text as it is looked for: without accents nor capitals. */
export const simple = text => text.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase()

/** ``hidden``: the paths the list leaves out, besides those its filter does. */
export function useLines(folder, hidden) {
  const filter = ref('')
  const sort = ref({ by: SORT.NAME, isReversed: false })
  const ticked = ref(new Set())
  // Whether somebody ticked here: until then, the page may do it.
  const wasTicked = ref(false)
  const showsOthers = ref(false)
  const drawn = ref(LINES_AT_ONCE)
  // Where a selection with Shift starts from, and what was ticked by then: it grows and shrinks from there.
  let from = null
  let before = new Set()
  const startFrom = (path, all) => {
    from = path
    before = new Set(all)
  }

  /** One line: where a second click on the same order turns it round. */
  function sortBy(by) {
    sort.value = { by, isReversed: sort.value.by === by && !sort.value.isReversed }
  }

  const lines = computed(() => {
    const wanted = simple(filter.value.trim())
    const kept = folder.listing.value.items.filter(
      one => simple(one.name).includes(wanted) && !hidden.value.has(one.path),
    )
    const { by, isReversed } = sort.value
    // By name, the server has them in the order people count; the heaviest and the newest come first.
    const sorted =
      by === SORT.NAME
        ? kept
        : kept.toSorted((a, b) => (by === SORT.SIZE ? b.size - a.size : b.mtime - a.mtime))
    const turned = isReversed ? sorted.toReversed() : sorted
    const isFolder = one => one.type === FILE_TYPE.FOLDER
    return [...turned.filter(isFolder), ...turned.filter(one => !isFolder(one))]
  })
  const shown = computed(() => lines.value.slice(0, drawn.value))
  const showMore = () => {
    if (drawn.value < lines.value.length) drawn.value += LINES_AT_ONCE
  }

  const tickedLines = computed(() => lines.value.filter(one => ticked.value.has(one.path)))

  function tick(path, { isRange = false, isAlone = false } = {}) {
    wasTicked.value = true
    const paths = lines.value.map(one => one.path)
    const start = paths.indexOf(from)
    const end = paths.indexOf(path)
    if (isRange && start >= 0) {
      const inside = paths.slice(Math.min(start, end), Math.max(start, end) + 1)
      ticked.value = new Set([...before, ...inside])
      return
    }
    const next = isAlone ? new Set() : new Set(ticked.value)
    if (!isAlone && next.has(path)) next.delete(path)
    else next.add(path)
    startFrom(path, next)
    ticked.value = next
  }
  /** Before a selection with Shift and the arrows: from this line, unless one is under way. */
  function startRange(path) {
    if (from !== null && ticked.value.has(path)) return
    ticked.value = new Set([...ticked.value, path])
    startFrom(path, ticked.value)
    wasTicked.value = true
  }
  /** One line more, or less, which nobody clicked: the page may still tick the others. */
  function tickOne(path, isOn) {
    const next = new Set(ticked.value)
    if (isOn) next.add(path)
    else next.delete(path)
    ticked.value = next
  }
  const tickAll = () => {
    wasTicked.value = true
    from = null
    const isAll = tickedLines.value.length === lines.value.length
    ticked.value = new Set(isAll ? [] : lines.value.map(one => one.path))
  }
  const untick = () => setTicked([])
  /** As in a folder that was just opened. */
  const letPageTick = () => {
    wasTicked.value = false
  }
  /** These lines and no other. */
  const setTicked = paths => {
    from = null
    wasTicked.value = true
    ticked.value = new Set(paths)
  }
  /** Ticked by the page, unless somebody did. */
  const tickThese = paths => {
    if (!wasTicked.value) ticked.value = new Set(paths)
  }

  // Elsewhere, nothing is ticked any more. Read again, what is gone is not either.
  watch(folder.spot, () => {
    filter.value = ''
    showsOthers.value = false
    drawn.value = LINES_AT_ONCE
    from = null
    ticked.value = new Set()
    wasTicked.value = false
  })
  watch(folder.listing, ({ items }) => {
    const there = new Set(items.map(one => one.path))
    const left = [...ticked.value].filter(path => there.has(path))
    if (left.length < ticked.value.size) ticked.value = new Set(left)
  })

  return {
    filter,
    sort,
    sortBy,
    lines,
    shown,
    showMore,
    showsOthers,
    ticked,
    wasTicked,
    tickedLines,
    tick,
    tickOne,
    startRange,
    tickAll,
    untick,
    setTicked,
    tickThese,
    letPageTick,
  }
}

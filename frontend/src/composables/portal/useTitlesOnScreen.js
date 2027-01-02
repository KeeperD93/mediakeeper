import { onBeforeUnmount } from 'vue'

/** Nearly whole: a browser rounds the edges of a line of text. */
const WHOLE = 0.98

/**
 * Tell which news have had their title on screen: in a window that scrolls, those past its edge have
 * not. ``say`` is given their ids, each of them once. Returns what goes in the ``ref`` of each title.
 */
export function useTitlesOnScreen(say) {
  const ids = new Map()
  const said = new Set()

  function tell(found) {
    const fresh = found.filter(id => !said.has(id))
    fresh.forEach(id => said.add(id))
    if (fresh.length) say(fresh)
  }

  // None in jsdom, nor in a browser too old to say it: whatever is drawn then counts.
  const watcher =
    typeof IntersectionObserver === 'function'
      ? new IntersectionObserver(
          entries =>
            tell(entries.filter(one => one.isIntersecting).map(({ target }) => ids.get(target))),
          { threshold: WHOLE },
        )
      : null
  onBeforeUnmount(() => watcher?.disconnect())

  const drawn = []
  return id => title => {
    if (!title) return
    ids.set(title, id)
    if (watcher) watcher.observe(title)
    else if (drawn.push(id) === 1) queueMicrotask(() => tell(drawn.splice(0)))
  }
}

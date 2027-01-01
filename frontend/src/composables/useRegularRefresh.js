import { onMounted, onUnmounted } from 'vue'

/**
 * Read again every `ms` for as long as the screen is shown: nothing is asked for a page
 * nobody looks at, which reads at once when they come back to it.
 */
export function useRegularRefresh(read, ms) {
  let timer = null

  function stop() {
    clearInterval(timer)
    timer = null
  }

  function start() {
    stop()
    if (!document.hidden) timer = setInterval(read, ms)
  }

  function onVisibility() {
    start()
    if (!document.hidden) read()
  }

  onMounted(() => {
    start()
    document.addEventListener('visibilitychange', onVisibility)
  })
  onUnmounted(() => {
    stop()
    document.removeEventListener('visibilitychange', onVisibility)
  })
}

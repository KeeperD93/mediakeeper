import { onUnmounted, ref } from 'vue'
import { useApi } from '@/composables/useApi'

const ASK_AGAIN_MS = 2000

/**
 * How many results a search through the whole library has. The server gives a full
 * page before it has read everything: the number is then "at least", and is asked
 * for again until it is the true one.
 */
export function useRunningTotal() {
  const { apiGet } = useApi()
  const total = ref(0)
  const atLeast = ref(false)
  let timer = null
  let followed = 0

  function stop() {
    clearTimeout(timer)
    followed++
  }

  /** `countUrl`: the same search, asking for no title. */
  function follow(answer, countUrl) {
    stop()
    const mine = followed
    total.value = answer.total || 0
    atLeast.value = !!(answer.counting || answer.partial)
    if (!answer.counting) return
    timer = setTimeout(async () => {
      const next = await apiGet(countUrl).catch(() => null)
      if (next && mine === followed) follow(next, countUrl)
    }, ASK_AGAIN_MS)
  }

  onUnmounted(stop)

  return { total, atLeast, follow, stop }
}

import { ref } from 'vue'

const FAIL_THRESHOLD = 3
const POLL_INTERVAL_MS = 5000

/**
 * Polls /api/health to drive the reconnect overlay.
 *
 * Once the server is back, the page loads again where it is: after a downtime,
 * or when `boot_id` changed between two successful checks, a restart too quick
 * to be noticed. It may be a new version. A restart closes no session: should
 * this one be over, the reloaded page finds out and asks for a sign-in.
 */
export function useBackendHealth({
  fetchApiResponse,
  router,
  reload = () => window.location.reload(),
  setInterval: setIntervalFn = (cb, ms) => setInterval(cb, ms),
  clearInterval: clearIntervalFn = id => clearInterval(id),
}) {
  const backendDown = ref(false)
  let pollHandle = null
  let failCount = 0
  let knownBootId = null

  async function tick() {
    if (router.currentRoute.value?.name === 'login') {
      failCount = 0
      backendDown.value = false
      return
    }

    let res
    try {
      res = await fetchApiResponse('/api/health', {
        retryOn401: false,
        redirectOn401: false,
      })
    } catch {
      failCount++
      if (failCount >= FAIL_THRESHOLD) backendDown.value = true
      return
    }

    if (!res?.ok) {
      failCount++
      if (failCount >= FAIL_THRESHOLD) backendDown.value = true
      return
    }

    let receivedBootId = null
    try {
      const data = await res.json()
      receivedBootId = typeof data?.boot_id === 'string' ? data.boot_id : null
    } catch {
      /* response body absent or non-JSON: treat as legacy backend */
    }

    const restarted = knownBootId && receivedBootId && receivedBootId !== knownBootId
    knownBootId = receivedBootId ?? knownBootId
    failCount = 0
    if (!restarted && !backendDown.value) return
    backendDown.value = false
    reload()
  }

  function start() {
    if (pollHandle) return
    pollHandle = setIntervalFn(tick, POLL_INTERVAL_MS)
  }

  function stop() {
    if (pollHandle) {
      clearIntervalFn(pollHandle)
      pollHandle = null
    }
  }

  return {
    backendDown,
    start,
    stop,
    tick,
  }
}

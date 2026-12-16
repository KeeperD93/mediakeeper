import { reactive, onMounted, onUnmounted, watch } from 'vue'
import { useAuth } from './useAuth'
import { useApi } from './useApi'
import { useRouter } from 'vue-router'

/**
 * Live counters shared across the sidebar.
 * Reactive singleton — a single poll even if several components use it.
 * Raw data (sessions, alerts) is also exposed to avoid the dashboard
 * making the same calls again.
 */
const counters = reactive({
  duplicates: 0,
  watchlistMissing: 0,
  activeSessions: 0,
})

// Raw shared data (reusable by other components)
const sharedData = reactive({
  sessions: [],
})

const CACHE_KEY = 'mk_sidebar_counters'
// How long a cached count may still be shown before the first poll answers.
// Past it, an empty badge beats a number from a page opened hours ago.
const CACHE_MAX_AGE_MS = 120_000

// Immediate retrieval from cache for instant display, while it can still be true
try {
  const cached = JSON.parse(sessionStorage.getItem(CACHE_KEY) || 'null')
  if (cached && Date.now() - (cached.at || 0) <= CACHE_MAX_AGE_MS) {
    counters.duplicates = cached.duplicates || 0
    counters.watchlistMissing = cached.watchlistMissing || 0
    counters.activeSessions = cached.activeSessions || 0
  }
} catch {
  /* silent: corrupted sessionStorage cache → keep defaults */
}

let refCount = 0
let timer = null

async function fetchCounters(api) {
  // Do not poll when not authenticated
  const { isAuthenticated } = useAuth()
  if (!isAuthenticated.value) return

  try {
    const [duplicates, watchlist, sessions, ignored] = await Promise.all([
      api.apiGet('/api/duplicates').catch(() => null),
      api.apiGet('/api/watchlist/scan/status').catch(() => null),
      api.apiGet('/api/emby/sessions').catch(() => null),
      api.apiGet('/api/duplicates/ignored').catch(() => null),
    ])

    // A call that did not answer clears its own counter: an empty badge says
    // nothing, the number from before the outage says something false. The
    // duplicates count needs both of its calls to mean anything.
    const ignoredKeys = Array.isArray(ignored) ? new Set(ignored.map(i => i.key)) : null
    counters.duplicates =
      Array.isArray(duplicates) && ignoredKeys
        ? duplicates.filter(item => !ignoredKeys.has(`${item.id}_${item.sources.length}`)).length
        : 0
    counters.watchlistMissing = watchlist?.total_missing || 0
    sharedData.sessions = Array.isArray(sessions) ? sessions : []
    counters.activeSessions = sharedData.sessions.filter(x => x.is_playing || x.is_paused).length

    try {
      sessionStorage.setItem(CACHE_KEY, JSON.stringify({ ...counters, at: Date.now() }))
    } catch {
      /* silent: sessionStorage quota/privacy mode */
    }
  } catch {
    /* silent: counter poll, retries on next interval */
  }
}

export function useSidebarCounters() {
  const api = useApi()

  function refresh() {
    return fetchCounters(api)
  }

  onMounted(() => {
    refCount++
    if (refCount === 1) {
      refresh()
      timer = setInterval(refresh, 45000)
    }
  })

  onUnmounted(() => {
    refCount--
    if (refCount <= 0) {
      refCount = 0
      if (timer) {
        clearInterval(timer)
        timer = null
      }
    }
  })

  // Refresh counters on every route change
  try {
    const router = useRouter()
    watch(
      () => router.currentRoute.value.path,
      () => {
        refresh()
      },
    )
  } catch {
    /* silent: router not available in test/SSR context */
  }

  return { counters, sharedData, fetchCounters: refresh }
}

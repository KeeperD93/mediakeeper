import { ref, reactive } from 'vue'
import { useApi } from '@/composables/useApi'
import { useToast } from '@/composables/useToast'
import { TOAST_TYPE } from '@/constants/toast'
import { formatBytes, GIGABYTE } from '@/utils/bytes'
import { useI18n } from 'vue-i18n'

// sessionStorage-backed module cache so duplicates count survives component
// remounts and doesn't re-hit the API on every dashboard open.
let __duplicatesCache = { loaded: false, count: null }
try {
  const cached =
    typeof sessionStorage !== 'undefined' ? sessionStorage.getItem('mk_duplicates_count') : null
  if (cached) __duplicatesCache = JSON.parse(cached)
} catch {
  /* silent: corrupted sessionStorage cache → use default */
}

const MAX_HISTORY = 15
// Said of a figure the server did not give; a figure not answered yet is null.
const UNKNOWN = '—'

const inBytes = gigabytes => formatBytes(gigabytes * GIGABYTE)

// Emby NowPlayingItem.Type -> i18n key for the toast subtitle. Unknown types
// fall back to the raw value; episodes use their SxxExx code instead.
const MEDIA_TYPE_KEYS = {
  Movie: 'dashboard.mediaType.movie',
  Episode: 'dashboard.mediaType.episode',
  Audio: 'dashboard.mediaType.audio',
  Trailer: 'dashboard.mediaType.trailer',
}

export function useDashboardData() {
  const { apiGet } = useApi()
  const { showToast } = useToast()
  const { t } = useI18n()

  const sys = reactive({ cpu: '—', cpuPct: 0, ram: '—', ramPct: 0, storage: '—', storagePct: 0 })
  const servicesList = ref([])
  const embyBaseUrl = ref('')
  // Emby Web 4.9+ deep-links require a ``&serverId=...`` query — kept
  // separately here so the hero card can compose the same link the
  // portal builds via ``build_emby_deep_link``.
  const embyServerId = ref('')
  const sessions = ref([])
  const allSessions = ref([])
  const logs = ref([])
  const alerts = ref([])
  const seenAlertIds = ref(new Set())
  const duplicatesCount = ref(__duplicatesCache.count)
  const watchlistLabel = ref(null)
  const watchlistScanAgo = ref('')
  const mediaStats = reactive({ plays: null, duration: null, storage: null, activeUsers: '0' })
  const topUsers = ref([])
  const leaderboardEntries = ref([])
  const cpuHistory = ref([])
  const ramHistory = ref([])
  const prevSessionIds = ref(new Set())

  function playNotifSound() {
    try {
      const ctx = new (window.AudioContext || window.webkitAudioContext)()
      const osc = ctx.createOscillator()
      const gain = ctx.createGain()
      osc.connect(gain)
      gain.connect(ctx.destination)
      osc.frequency.value = 880
      osc.type = 'sine'
      gain.gain.value = 0.08
      gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.3)
      osc.start(ctx.currentTime)
      osc.stop(ctx.currentTime + 0.3)
    } catch {
      /* silent: AudioContext blocked by browser (no user gesture) */
    }
  }

  async function loadSystemStats() {
    try {
      const d = await apiGet('/api/stats/system')
      if (!d) return
      sys.cpu = d.cpu?.label ?? '—'
      sys.cpuPct = d.cpu?.percent ?? 0
      sys.ram = d.ram ? [d.ram.used_gb, d.ram.total_gb].map(inBytes).join(' / ') : '—'
      sys.ramPct = d.ram?.percent ?? 0
      sys.storagePct = d.storage?.percent ?? 0
      sys.storage = d.storage ? t('dashboard.diskFree', { size: inBytes(d.storage.free_gb) }) : '—'
      cpuHistory.value = [...cpuHistory.value.slice(-(MAX_HISTORY - 1)), d.cpu?.percent ?? 0]
      ramHistory.value = [...ramHistory.value.slice(-(MAX_HISTORY - 1)), d.ram?.percent ?? 0]
    } catch {
      /* silent: dashboard poll, retries on next tick */
    }
  }

  async function loadServices() {
    try {
      const d = await apiGet('/api/settings/tools')
      if (!d) return
      const MEDIA_SOURCES = ['emby', 'plex', 'jellyfin']
      const list = await Promise.all(
        Object.entries(d).map(async ([k, tool]) => {
          if (!tool.enabled || !MEDIA_SOURCES.includes(k)) return null
          let online
          try {
            const p = await apiGet(`/api/settings/tools/${k}/ping`)
            online = p?.online ?? false
          } catch {
            online = false
          }
          if (k === 'emby') {
            // Prefer the optional HTTPS ``public_url`` over the internal
            // ``url`` so the dashboard "Watch on Emby" deep-link mirrors
            // what the portal builds via ``get_emby_public_url``. Falls
            // back to the internal URL when no public URL is configured.
            const pub = (tool.public_url || '').trim()
            const internal = (tool.url || '').trim()
            const chosen = pub || internal
            if (chosen) embyBaseUrl.value = chosen.replace(/\/$/, '')
            embyServerId.value = (tool.server_id || '').trim()
          }
          return { key: k, label: tool.label || k.charAt(0).toUpperCase() + k.slice(1), online }
        }),
      )
      servicesList.value = list.filter(Boolean)
    } catch {
      /* silent: dashboard poll, retries on next tick */
    }
  }

  async function loadSessions() {
    try {
      const d = await apiGet('/api/emby/sessions')
      if (!d) return
      const all = Array.isArray(d) ? d : []
      allSessions.value = all
      const active = all.filter(s => s.is_playing || s.is_paused)
      const newIds = new Set(active.map(s => s.session_id || s.user + s.media))
      if (prevSessionIds.value.size > 0) {
        for (const s of active) {
          const sid = s.session_id || s.user + s.media
          if (!prevSessionIds.value.has(sid)) {
            const title = s.series || s.media || t('dashboard.aMedia')
            const typeKey = MEDIA_TYPE_KEYS[s.media_type]
            showToast(t('dashboard.nowWatching', { user: s.user, title }), TOAST_TYPE.MEDIA, 5000, {
              thumb: s.thumb_url || null,
              user: s.user,
              subtitle:
                s.episode || (typeKey ? t(typeKey) : s.media_type) || t('dashboard.nowPlaying'),
            })
            playNotifSound()
          }
        }
      }
      prevSessionIds.value = newIds
      // Only update sessions if data actually changed (avoids resetting carousel timer)
      const key = s =>
        (s.session_id || s.user + s.media) +
        '|' +
        (s.is_playing ? '1' : '0') +
        '|' +
        (s.progress || 0)
      const newKey = active.map(key).join(',')
      const oldKey = sessions.value.map(key).join(',')
      if (newKey !== oldKey) sessions.value = active
    } catch {
      /* silent: dashboard poll, retries on next tick */
    }
  }

  async function loadLogs() {
    try {
      const d = await apiGet('/api/emby/logs')
      if (d) logs.value = (Array.isArray(d) ? d : []).slice(0, 50)
    } catch {
      /* silent: dashboard poll */
    }
  }
  async function loadSeenAlerts() {
    try {
      const d = await apiGet('/api/alerts/seen')
      if (d?.seen) seenAlertIds.value = new Set(d.seen.map(String))
    } catch {
      /* silent: dashboard poll */
    }
  }
  async function loadAlerts() {
    try {
      const d = await apiGet('/api/emby/alerts')
      if (d) alerts.value = Array.isArray(d) ? d : []
    } catch {
      /* silent: dashboard poll */
    }
  }

  async function loadDuplicates() {
    if (__duplicatesCache.loaded) {
      duplicatesCount.value = __duplicatesCache.count
      return
    }
    let count
    try {
      count = (await apiGet('/api/duplicates/count'))?.count
    } catch {
      /* silent: no answer is no number */
    }
    // Not kept: the next visit asks again.
    if (typeof count !== 'number') {
      duplicatesCount.value ??= UNKNOWN
      return
    }
    duplicatesCount.value = String(count)
    __duplicatesCache = { loaded: true, count: duplicatesCount.value }
    try {
      sessionStorage.setItem('mk_duplicates_count', JSON.stringify(__duplicatesCache))
    } catch {
      /* silent: sessionStorage unavailable */
    }
  }

  async function loadWatchlist() {
    try {
      const d = await apiGet('/api/watchlist/scan/status')
      if (d?.ready) {
        const m = d.total_missing || 0
        watchlistLabel.value =
          m > 0 ? `${m} ${t('watchlist.missing').toLowerCase()}` : t('sidebar.watchlist')
        if (d.finished_at) {
          const min = Math.floor((Date.now() - new Date(d.finished_at).getTime()) / 60000)
          if (min < 1) watchlistScanAgo.value = t('dashboard.justNow')
          else if (min < 60) watchlistScanAgo.value = t('dashboard.minutesAgo', { min })
          else watchlistScanAgo.value = t('dashboard.hoursAgo', { h: Math.floor(min / 60) })
        }
      }
    } catch {
      /* silent: dashboard poll */
    }
    watchlistLabel.value ??= UNKNOWN
  }

  async function loadMediaStats() {
    try {
      const totals = await apiGet('/api/stats/totals')
      if (totals) {
        mediaStats.plays = (totals.total_plays || 0).toLocaleString(undefined)
        const h = Math.floor((totals.total_duration_ticks || 0) / 1e7 / 3600)
        mediaStats.duration = h > 0 ? h.toLocaleString(undefined) + 'h' : UNKNOWN
        mediaStats.activeUsers = String(totals.active_users_24h || 0)
        mediaStats.storage = totals.total_storage_bytes
          ? formatBytes(totals.total_storage_bytes)
          : UNKNOWN
      }
      const pb = await apiGet('/api/stats/playback?days=99999')
      if (pb?.top_users_hours) topUsers.value = pb.top_users_hours.slice(0, 3)
    } catch {
      /* silent: dashboard poll */
    }
    for (const figure of ['plays', 'duration', 'storage']) mediaStats[figure] ??= UNKNOWN
  }

  async function loadLeaderboard() {
    try {
      // Backoffice-side endpoint: MK admin auth only, no Portal session
      // required. Prevents the noisy 401 and the empty-until-login widget
      // we had when we hit /api/portal/catalog/profile-full from here.
      const data = await apiGet('/api/stats/portal-monthly-leaderboard')
      leaderboardEntries.value = data?.leaderboard || []
    } catch {
      leaderboardEntries.value = []
    }
  }

  return {
    sys,
    servicesList,
    embyBaseUrl,
    embyServerId,
    sessions,
    allSessions,
    logs,
    alerts,
    seenAlertIds,
    duplicatesCount,
    watchlistLabel,
    watchlistScanAgo,
    mediaStats,
    topUsers,
    leaderboardEntries,
    cpuHistory,
    ramHistory,
    loadSystemStats,
    loadServices,
    loadSessions,
    loadLogs,
    loadSeenAlerts,
    loadAlerts,
    loadDuplicates,
    loadWatchlist,
    loadMediaStats,
    loadLeaderboard,
  }
}

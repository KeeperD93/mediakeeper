import { ref, computed, reactive, readonly } from 'vue'
import { useI18n } from 'vue-i18n'
import { useApi, resolveApiError } from './useApi'
import { useToast } from './useToast'
import { TOAST_TYPE } from '@/constants/toast'
import { isMovie } from '@/constants/media'
import { EPISODE_STATUS } from '@/constants/watchlist'
import { TRAILER_SOURCE } from '@/constants/trailers'

const SCAN_POLL_MS = 2000
// In a row: a server that starts again answers within that time.
const SCAN_POLL_FAILURES = 15

// Singleton state
const data = ref(null)
const ignored = ref([])
const tracked = ref([])
const loading = ref(false)
const calCache = {}
// Month key -> the refusal the server named, so a screen tells an outage from an empty
// month instead of drawing a grid with holes in it. A month never holds both a refusal
// and a cache entry: the fetch writes one or the other, and nothing else creates an
// entry for a month that has none. Read right after the fetch of that same month.
const calErrors = reactive({})
let calDirty = false
let _scanSeq = 0 // monotonic token so only the latest scan fetch writes data

// Timeline & Calendar — singleton, pre-filled in the background
const timelineItems = ref([])
const timelineLoading = ref(true)
const calVersion = ref(0) // tells the calendar a month changed

const { apiGet, apiFetch, apiPost } = useApi()
const { showToast } = useToast()
let _t = k => k // fallback until useI18n is initialized

// Computed
const ignoredSet = computed(() => new Set(ignored.value))

const missingCount = computed(() => {
  if (!data.value?.series) return 0
  const ign = ignoredSet.value
  return data.value.series.reduce(
    (sum, s) =>
      sum +
      (s.seasons || []).reduce(
        (a, sn) =>
          a +
          sn.episodes.filter(
            e =>
              e.status === EPISODE_STATUS.MISSING &&
              !ign.has(`${s.tmdb_id}_s${sn.season}_e${e.episode}`),
          ).length,
        0,
      ),
    0,
  )
})

const upcomingCount = computed(() => {
  if (!data.value?.series) return 0
  return data.value.series.reduce((sum, s) => sum + (s.upcoming_count || 0), 0)
})

// Actions

async function loadIgnored() {
  try {
    const d = await apiGet('/api/watchlist/ignored')
    if (d?.ignored) ignored.value = d.ignored
  } catch {
    /* ignore */
  }
}

async function loadTracked() {
  try {
    const d = await apiGet('/api/watchlist/tracked')
    if (Array.isArray(d)) tracked.value = d
  } catch {
    /* ignore */
  }
}

async function _fetchScan() {
  // Only the latest scan wins: a slower in-flight fetch (e.g. the initial load
  // still running when the viewer switches language) must not overwrite a newer
  // locale's result.
  const seq = ++_scanSeq
  loading.value = true
  try {
    const d = await apiGet('/api/watchlist/scan')
    if (d && seq === _scanSeq) data.value = d
  } catch {
    /* ignore */
  }
  if (seq === _scanSeq) loading.value = false
}

async function loadScan() {
  if (loading.value) return
  await _fetchScan()
  await followScan()
}

/** The page was opened again while its scan went on. */
async function followScan() {
  let status
  try {
    status = await apiGet('/api/watchlist/scan/status')
  } catch {
    return // The results are shown: only the news of a scan is missing.
  }
  if (status?.running && !loading.value) await showNextScan()
}

const pause = ms => new Promise(resolve => setTimeout(resolve, ms))

/** Until the scan under way ends: it takes minutes, longer than one request may last. */
async function scanEnd() {
  let failures = 0
  for (;;) {
    try {
      const status = await apiGet('/api/watchlist/scan/status')
      failures = 0
      if (!status.running) {
        // Neither an end nor an error: the server started again in the middle.
        if (status.error || !status.finished_at) throw new ScanStopped(status.error ?? '')
        return
      }
    } catch (err) {
      failures += 1
      if (err instanceof ScanStopped || failures === SCAN_POLL_FAILURES) throw err
    }
    await pause(SCAN_POLL_MS)
  }
}

class ScanStopped extends Error {}

async function startScan() {
  try {
    await apiPost('/api/watchlist/scan/refresh')
  } catch (err) {
    // Somebody else asked for it: its end is the one to wait for.
    if (err?.message !== 'scan_already_running') throw err
  }
}

const refreshScan = () => showNextScan(startScan)

/** The scan under way, unless ``start`` begins one, shown once it ends. */
async function showNextScan(start) {
  loading.value = true
  try {
    await start?.()
    await scanEnd()
    await _fetchScan()
    showToast(_t('watchlist.scanDone'), TOAST_TYPE.OK)
  } catch (err) {
    // The server names its refusal (Emby unreachable, not configured…) so the
    // viewer learns why nothing moved; the generic message covers the rest.
    console.error('[useWatchlist.refreshScan]', err)
    showToast(resolveApiError(err?.message, 'watchlist.scanError'), TOAST_TYPE.ERR)
  }
  loading.value = false
}

// The list never shows what the server did not keep.
function sayNotSaved(where, err) {
  console.error(`[useWatchlist.${where}]`, err)
  const text = resolveApiError(err?.message, 'common.apiError.saveFailed')
  if (text) showToast(text, TOAST_TYPE.ERR)
}

async function ignore(keys, text) {
  const added = keys.filter(k => !ignored.value.includes(k))
  ignored.value.push(...added)
  try {
    await apiPost('/api/watchlist/ignored/add', { keys })
  } catch (err) {
    ignored.value = ignored.value.filter(k => !added.includes(k))
    sayNotSaved('ignore', err)
    return
  }
  showToast(text, TOAST_TYPE.OK, 2000)
}

const ignoreEpisode = key => ignore([key], _t('watchlist.episodeIgnored'))

const ignoreMultiple = keys => ignore(keys, _t('watchlist.ignoredCount', { count: keys.length }))

async function restoreKeys(keys) {
  try {
    await apiPost('/api/watchlist/ignored/remove', { keys })
    ignored.value = ignored.value.filter(k => !keys.includes(k))
    showToast(_t('watchlist.restored'), TOAST_TYPE.OK, 2000)
  } catch (err) {
    sayNotSaved('restoreKeys', err)
  }
}

async function toggleTrack(item) {
  const isT = tracked.value.some(
    t => t.tmdb_id === item.tmdb_id && t.media_type === item.media_type,
  )
  try {
    if (isT) {
      await apiPost('/api/watchlist/tracked/remove', {
        tmdb_id: item.tmdb_id,
        media_type: item.media_type,
      })
      tracked.value = tracked.value.filter(
        t => !(t.tmdb_id === item.tmdb_id && t.media_type === item.media_type),
      )
      _removeFromCalCache(item.tmdb_id)
    } else {
      await apiPost('/api/watchlist/tracked/add', {
        tmdb_id: item.tmdb_id,
        media_type: item.media_type,
        name: item.name,
        poster: item.poster || '',
        overview: item.overview || '',
        release_date: item.release_date || '',
        year: item.year || '',
        total_seasons: item.total_seasons || 0,
        total_episodes: item.total_episodes || 0,
      })
      tracked.value.push(item)
      if (isMovie(item) && item.release_date) {
        _addMovieToCalCache(item)
      } else {
        calDirty = true
      }
    }
    // Instant rebuild from the refreshed cache
    _rebuildTimeline()
    calVersion.value++
    showToast(isT ? _t('watchlist.unfollowed') : _t('watchlist.followed'), TOAST_TYPE.OK, 2000)
  } catch {
    showToast(_t('common.networkError'), TOAST_TYPE.ERR)
  }
}

function _removeFromCalCache(tmdbId) {
  for (const ck of Object.keys(calCache)) {
    if (Array.isArray(calCache[ck])) {
      calCache[ck] = calCache[ck].filter(it => it.tmdb_id !== tmdbId)
    }
  }
}

function _addMovieToCalCache(item) {
  if (!item.release_date) return
  const [y, m] = item.release_date.split('-')
  const ck = `${parseInt(y)}-${parseInt(m)}`
  if (!calCache[ck]) return
  calCache[ck].push({
    date: item.release_date,
    series_name: item.name,
    series_id: '',
    tmdb_id: item.tmdb_id,
    season: 0,
    episode: 0,
    episode_name: '',
    poster: item.poster || '',
    emby_poster: '',
    source: TRAILER_SOURCE.TRACKED,
    overview: (item.overview || '').slice(0, 300),
    total_seasons: 0,
    total_episodes: 0,
    first_air_date: item.release_date,
    is_movie: true,
  })
  calCache[ck].sort((a, b) => a.date.localeCompare(b.date))
}

function _rebuildTimeline() {
  const seen = new Set(),
    out = []
  for (const items of Object.values(calCache)) {
    if (!Array.isArray(items)) continue
    for (const it of items) {
      const k = `${it.series_name}_${it.date}_${it.season}_${it.episode}`
      if (!seen.has(k)) {
        seen.add(k)
        out.push({ ...it, _key: k })
      }
    }
  }
  timelineItems.value = out.sort((a, b) => a.date.localeCompare(b.date))
}

function isTracked(tmdbId, mediaType) {
  return tracked.value.some(t => t.tmdb_id === tmdbId && t.media_type === mediaType)
}

async function getCalendar(year, month) {
  if (calDirty) {
    Object.keys(calCache).forEach(k => delete calCache[k])
    calDirty = false
  }
  const ck = `${year}-${month}`
  if (calCache[ck]) return calCache[ck]
  try {
    const d = await apiGet(`/api/watchlist/calendar?year=${year}&month=${month}`)
    if (d) calCache[ck] = d
    delete calErrors[ck]
    return d || []
  } catch (err) {
    // The server names its refusal rather than answering an empty month: the screen
    // says the media server did not answer, where holes would have read as real.
    console.error('[useWatchlist.getCalendar]', err)
    calErrors[ck] = err?.message || 'unknown'
    return []
  }
}

/** The refusal named for this month, '' when it answered. */
function calendarError(year, month) {
  return calErrors[`${year}-${month}`] || ''
}

async function prefetchCalendar() {
  const n = new Date()

  // Phase 1 : 3 mois urgents (autour d'aujourd'hui)
  const urgent = []
  for (let i = -1; i <= 1; i++) {
    const d = new Date(n.getFullYear(), n.getMonth() + i, 1)
    urgent.push(getCalendar(d.getFullYear(), d.getMonth() + 1))
  }
  await Promise.all(urgent)
  _rebuildTimeline()
  timelineLoading.value = false

  // Phase 2: the remaining 12 months in the background
  const remaining = []
  for (let i = -7; i <= 7; i++) {
    if (i >= -1 && i <= 1) continue
    const d = new Date(n.getFullYear(), n.getMonth() + i, 1)
    remaining.push({ y: d.getFullYear(), m: d.getMonth() + 1 })
  }
  for (let j = 0; j < remaining.length; j += 3) {
    const batch = remaining.slice(j, j + 3).map(r => getCalendar(r.y, r.m))
    await Promise.all(batch)
    _rebuildTimeline()
  }
}

async function reloadForLocale() {
  // Locale changed: the backend re-localizes display fields per request, so
  // drop the locale-specific caches and refetch what the views show. Force the
  // scan refetch (_fetchScan, not loadScan) so an in-flight scan can't swallow
  // the locale refresh via loadScan's loading guard.
  Object.keys(calCache).forEach(k => delete calCache[k])
  calDirty = false
  timelineLoading.value = true
  await _fetchScan()
  await prefetchCalendar()
  calVersion.value++
}

async function searchTMDB(q) {
  try {
    const res = await apiFetch(`/api/watchlist/search?q=${encodeURIComponent(q)}`)
    if (res?.ok) return await res.json()
    return []
  } catch {
    return []
  }
}

export function useWatchlist() {
  const { t } = useI18n()
  _t = t
  return {
    data: readonly(data),
    ignored,
    tracked,
    loading: readonly(loading),
    ignoredSet,
    missingCount,
    upcomingCount,
    loadIgnored,
    loadTracked,
    loadScan,
    refreshScan,
    ignoreEpisode,
    ignoreMultiple,
    restoreKeys,
    toggleTrack,
    isTracked,
    getCalendar,
    calendarError,
    calVersion,
    timelineItems: readonly(timelineItems),
    timelineLoading: readonly(timelineLoading),
    prefetchCalendar,
    reloadForLocale,
    searchTMDB,
  }
}

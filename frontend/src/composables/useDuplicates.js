import { ref, computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useApi } from '@/composables/useApi'
import { useToast } from '@/composables/useToast'
import { TOAST_TYPE } from '@/constants/toast'
import { useDuplicateDeletions } from '@/composables/useDuplicateDeletions'
import { useDuplicateRules } from '@/composables/useDuplicateRules'
import { useDuplicateTrash } from '@/composables/useDuplicateTrash'
import { formatBytes } from '@/utils/bytes'
import { doubKey, reclaimableBytes } from '@/utils/duplicates'

export function useDuplicates() {
  const { t } = useI18n()
  const { apiGet, apiPost } = useApi()
  const { showToast } = useToast()

  const duplicates = ref([])
  const loading = ref(true)
  const refreshing = ref(false)
  const ignoredItems = ref([])
  // null until answered: without it, a title set aside would pass for one to clean.
  const ignoredRead = ref(null)
  const history = ref([])
  const historyCursor = ref(null)
  const historyHasMore = ref(false)
  const loadingMoreHistory = ref(false)
  const historyStats = ref({ total_deleted: 0, total_bytes_freed: 0 })
  const { rules, rulesRead, loadRules } = useDuplicateRules()

  // Stored client-side until the backend exposes a server-tracked timestamp.
  // TODO: replace with `data.last_detection` from `/api/duplicates` once the
  //       backend persists the last successful detection run.
  const LAST_DETECTION_KEY = 'mk_doublon_last_detection'
  const initialDetection = Number(localStorage.getItem(LAST_DETECTION_KEY))
  const lastDetection = ref(
    Number.isFinite(initialDetection) && initialDetection > 0 ? initialDetection : null,
  )

  const ignoredKeys = computed(() => new Set(ignoredItems.value.map(i => i.key)))
  const activeDuplicates = computed(() =>
    duplicates.value.filter(d => !ignoredKeys.value.has(doubKey(d))),
  )

  const totalReclaimable = computed(() =>
    formatBytes(activeDuplicates.value.reduce((sum, item) => sum + reclaimableBytes(item), 0)),
  )

  let _duplicatesLastLoad = 0
  async function readDuplicates(force) {
    const d = await apiGet('/api/duplicates' + (force ? '?force=true' : ''))
    if (!d) return
    duplicates.value = d
    _duplicatesLastLoad = Date.now()
    // Persist the timestamp on every successful fetch (initial mount
    // included) so the label has something to show before the user
    // has clicked « Détecter ». Imprecise by ±backend-cache-TTL until
    // `data.last_detection` is exposed server-side.
    lastDetection.value = _duplicatesLastLoad
    localStorage.setItem(LAST_DETECTION_KEY, String(_duplicatesLastLoad))
  }
  async function loadDuplicates(force = false) {
    if (!force && duplicates.value.length > 0 && Date.now() - _duplicatesLastLoad < 60000) {
      loading.value = false
      return
    }
    if (force) refreshing.value = true
    else loading.value = true
    try {
      await readDuplicates(force)
    } catch {
      showToast(t('duplicates.errorDetection'), TOAST_TYPE.ERR)
    } finally {
      loading.value = false
      if (force) {
        refreshing.value = false
        showToast(t('duplicates.detectionDone'), TOAST_TYPE.OK, 2500)
      }
    }
  }
  async function loadIgnored() {
    try {
      const d = await apiGet('/api/duplicates/ignored')
      if (Array.isArray(d)) ignoredItems.value = d
      ignoredRead.value = Array.isArray(d)
    } catch (e) {
      console.error('[useDuplicates.loadIgnored]', e)
      ignoredRead.value = false
    }
  }
  // Cursor-paginated history: ``append=true`` fetches+appends the next page.
  async function loadHistory(append = false) {
    if (append && (!historyHasMore.value || loadingMoreHistory.value)) return
    if (append) loadingMoreHistory.value = true
    try {
      const params = new URLSearchParams()
      if (append && historyCursor.value) params.set('cursor', historyCursor.value)
      const d = await apiGet(`/api/duplicates/history?${params}`)
      const items = d?.items || (Array.isArray(d) ? d : [])
      history.value = append ? [...history.value, ...items] : items
      historyCursor.value = d?.next_cursor || null
      historyHasMore.value = !!d?.has_more
    } catch {
      /* silent: background fetch, list stays empty */
    } finally {
      loadingMoreHistory.value = false
    }
  }
  async function loadHistoryStats() {
    try {
      const d = await apiGet('/api/duplicates/history/stats')
      if (d) historyStats.value = d
    } catch {
      /* silent: background fetch, stats stay empty */
    }
  }

  async function ignoreDuplicate(item) {
    const key = doubKey(item)
    try {
      await apiPost('/api/duplicates/ignored/add', { keys: [key], titles: [item.title || ''] })
      ignoredItems.value.push({ key, title: item.title, ignored_at: new Date().toISOString() })
      showToast(t('duplicates.ignored'), TOAST_TYPE.OK, 2000)
    } catch {
      showToast(t('common.networkError'), TOAST_TYPE.ERR)
    }
  }
  async function restoreDuplicate(key) {
    try {
      await apiPost('/api/duplicates/ignored/remove', { keys: [key] })
      ignoredItems.value = ignoredItems.value.filter(i => i.key !== key)
      showToast(t('duplicates.restored'), TOAST_TYPE.OK, 2000)
    } catch {
      showToast(t('common.networkError'), TOAST_TYPE.ERR)
    }
  }
  async function restoreDuplicates(keys) {
    if (!keys?.length) return
    try {
      await apiPost('/api/duplicates/ignored/remove', { keys })
      const set = new Set(keys)
      ignoredItems.value = ignoredItems.value.filter(i => !set.has(i.key))
      showToast(t('duplicates.restored'), TOAST_TYPE.OK, 2000)
    } catch {
      showToast(t('common.networkError'), TOAST_TYPE.ERR)
    }
  }
  const trash = useDuplicateTrash({
    // A file put back may be a copy again. A list that could not be read stays as it was.
    afterGesture: () =>
      Promise.all([readDuplicates().catch(() => {}), loadHistory(), loadHistoryStats()]),
  })
  const { deleting, rulesMatchCount, applyRules, deleteSource, keepSource } = useDuplicateDeletions(
    {
      duplicates,
      activeDuplicates,
      ignoredRead,
      rules,
      readDuplicates,
      loadHistory,
      loadHistoryStats,
      trash,
    },
  )
  function refresh() {
    loadDuplicates(true)
  }

  return {
    duplicates,
    loading,
    refreshing,
    ignoredItems,
    ignoredRead,
    history,
    historyHasMore,
    loadingMoreHistory,
    historyStats,
    rules,
    rulesRead,
    deleting,
    lastDetection,
    activeDuplicates,
    totalReclaimable,
    rulesMatchCount,
    loadRules,
    applyRules,
    loadDuplicates,
    loadIgnored,
    loadHistory,
    loadHistoryStats,
    ignoreDuplicate,
    restoreDuplicate,
    restoreDuplicates,
    deleteSource,
    keepSource,
    refresh,
    ...trash,
  }
}

import { ref, computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { resolveScopedError, useApi } from '@/composables/useApi'
import { useToast } from '@/composables/useToast'
import { TOAST_TYPE } from '@/constants/toast'
import { useConfirm } from '@/composables/useConfirm'
import { bestSource, doubKey, formatBytes, getDeleteTargets } from '@/utils/duplicates'

// Files per request, so that each one is answered before a proxy gives up on it.
const DELETE_CHUNK = 20

export function useDuplicates() {
  const { t } = useI18n()
  const { apiGet, apiPost } = useApi()
  const { showToast } = useToast()
  const mkConfirm = useConfirm()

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
  const rules = ref([])
  const deleting = ref(false)

  // Stored client-side until the backend exposes a server-tracked timestamp.
  // TODO: replace with `data.last_detection` from `/api/duplicates` once the
  //       backend persists the last successful detection run.
  const LAST_DETECTION_KEY = 'mk_doublon_last_detection'
  const RULES_STORAGE_KEY = 'mk_doublon_rules'
  const initialDetection = Number(localStorage.getItem(LAST_DETECTION_KEY))
  const lastDetection = ref(
    Number.isFinite(initialDetection) && initialDetection > 0 ? initialDetection : null,
  )

  try {
    rules.value = JSON.parse(localStorage.getItem(RULES_STORAGE_KEY) || '[]')
  } catch {
    rules.value = []
  }
  function saveRules() {
    localStorage.setItem(RULES_STORAGE_KEY, JSON.stringify(rules.value))
  }

  const ignoredKeys = computed(() => new Set(ignoredItems.value.map(i => i.key)))
  const activeDuplicates = computed(() =>
    duplicates.value.filter(d => !ignoredKeys.value.has(doubKey(d))),
  )

  const totalReclaimable = computed(() => {
    let total = 0
    for (const item of activeDuplicates.value) {
      const best = bestSource(item)
      if (!best) continue
      total += item.sources
        .filter(s => s.path !== best.path)
        .reduce((a, s) => a + (s.size_bytes || 0), 0)
    }
    return formatBytes(total)
  })

  const rulesTargets = computed(() =>
    (ignoredRead.value ? activeDuplicates.value : []).flatMap(item => {
      const doomed = getDeleteTargets(item, rules.value)
      const kept = item.sources.filter(s => !doomed.includes(s))
      return doomed.map(src => ({ item, src, kept }))
    }),
  )
  const rulesMatchCount = computed(() => rulesTargets.value.length)
  async function applyRules() {
    // The files counted in the question, whatever the list becomes meanwhile.
    const targets = rulesTargets.value
    if (!targets.length) return
    const count = targets.length
    const size = formatBytes(targets.reduce((sum, { src }) => sum + (src.size_bytes || 0), 0))
    const confirmed = await mkConfirm({
      title: t('common.confirmTitle.delete'),
      message: t('duplicates.applyRulesConfirm', { count, size }, count),
      variant: 'danger',
      confirmLabel: t('common.delete'),
    })
    if (!confirmed) return
    const deleted = await deleteCopies(targets)
    if (deleted) showToast(t('duplicates.filesDeletedByRules', { count: deleted }), TOAST_TYPE.OK)
  }

  let _duplicatesLastLoad = 0
  async function loadDuplicates(force = false) {
    if (!force && duplicates.value.length > 0 && Date.now() - _duplicatesLastLoad < 60000) {
      loading.value = false
      return
    }
    if (force) refreshing.value = true
    else loading.value = true
    try {
      const d = await apiGet('/api/duplicates' + (force ? '?force=true' : ''))
      if (d) {
        duplicates.value = d
        _duplicatesLastLoad = Date.now()
        // Persist the timestamp on every successful fetch (initial mount
        // included) so the label has something to show before the user
        // has clicked « Détecter ». Imprecise by ±backend-cache-TTL until
        // `data.last_detection` is exposed server-side.
        const now = Date.now()
        lastDetection.value = now
        localStorage.setItem(LAST_DETECTION_KEY, String(now))
      }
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
  /**
   * Delete copies, each with the versions the user was told would stay: the
   * server checks one of them on the disk first. Resolves to the number deleted.
   */
  async function deleteCopies(targets) {
    let deleted = 0
    const failures = new Map()
    const fail = (code, count) => failures.set(code, (failures.get(code) || 0) + count)
    deleting.value = true
    for (let i = 0; i < targets.length; i += DELETE_CHUNK) {
      const chunk = targets.slice(i, i + DELETE_CHUNK)
      try {
        const { results } = await apiPost('/api/duplicates/delete', {
          copies: chunk.map(({ src, kept }) => ({ path: src.path, kept: kept.map(s => s.path) })),
        })
        const done = chunk.filter((_, n) => !results[n].error)
        results.filter(r => r.error).forEach(r => fail(r.error, 1))
        deleted += done.length
        await forgetCopies(done)
      } catch (e) {
        console.error('[useDuplicates.deleteCopies]', e)
        fail(e.message, targets.length - i)
        break
      }
    }
    deleting.value = false
    for (const [code, count] of failures) {
      const reason = resolveScopedError('duplicates.errors', code, 'duplicates.errors.failed')
      showToast(t('duplicates.notDeleted', { count, reason }, count), TOAST_TYPE.ERR)
    }
    return deleted
  }
  async function forgetCopies(copies) {
    if (!copies.length) return
    for (const { item, src } of copies) {
      item.sources = item.sources.filter(s => s.path !== src.path)
      if (item.copies) item.copies--
      historyStats.value.total_deleted++
      historyStats.value.total_bytes_freed += src.size_bytes || 0
    }
    duplicates.value = duplicates.value.filter(d => d.sources.length > 1)
    try {
      await apiPost('/api/duplicates/history/add', {
        entries: copies.map(({ item, src }) => ({
          title: item.title,
          filename: src.name,
          size_bytes: src.size_bytes || 0,
          action: 'deleted',
        })),
      })
    } catch {
      /* silent: history tracking is best-effort */
    }
  }
  async function deleteSource(item, src) {
    const kept = item.sources.filter(s => s.path !== src.path)
    const confirmed = await mkConfirm({
      title: t('common.confirmTitle.delete'),
      message: `${t('duplicates.deleteFile')}\n${src.path}`,
      variant: 'danger',
      confirmLabel: t('common.delete'),
    })
    if (!confirmed) return
    if (await deleteCopies([{ item, src, kept }]))
      showToast(t('duplicates.fileDeleted'), TOAST_TYPE.OK)
  }
  async function keepSource(item, keepSrc) {
    const targets = item.sources
      .filter(s => s.path !== keepSrc.path)
      .map(src => ({ item, src, kept: [keepSrc] }))
    if (!targets.length) return
    const confirmed = await mkConfirm({
      title: t('common.confirmTitle.keepOne'),
      message: t('duplicates.keepConfirm', { n: targets.length }),
      variant: 'warn',
    })
    if (!confirmed) return
    const deleted = await deleteCopies(targets)
    if (deleted) showToast(t('duplicates.cleaned', { n: deleted }), TOAST_TYPE.OK)
  }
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
    deleting,
    lastDetection,
    activeDuplicates,
    totalReclaimable,
    rulesMatchCount,
    saveRules,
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
  }
}

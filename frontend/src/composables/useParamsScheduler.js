import { ref, reactive } from 'vue'
import { resolveApiError, useApi } from '@/composables/useApi'
import { useConfirm } from '@/composables/useConfirm'
import { useToast } from '@/composables/useToast'
import { TOAST_TYPE } from '@/constants/toast'
import { TASK_STATUS } from '@/constants/scheduler'
import { useI18n } from 'vue-i18n'
import { localizedDateTime } from '@/utils/datetime'

const schedTasks = ref([])
const schedCaches = ref([])
const schedLoading = ref(false)
const schedCachesLoading = ref(false)
const schedEditValues = reactive({})
let pollTimer = null
let pollEvery = 0
let idleTurns = 0
let cachesPollTimer = null
let tabShown = false

// Cache stats refresh cadence. Short enough that the admin sees
// counters move as searches happen on the portal, long enough not
// to spam the API for a panel that's mostly observational.
const CACHES_POLL_MS = 5000
const TASKS_POLL_MS = 2000
// Nothing under way: a task starts by itself, or tries again, minutes later.
const TASKS_IDLE_POLL_MS = 15_000
// In a row: between the turn that takes a click and the first step, a task looks idle.
const IDLE_TURNS_BEFORE_SLOWING = 2
const LAUNCH_RELOAD_DELAY_MS = 1500
const RUN_BUTTON_BUSY_MS = 4000
const MIN_INTERVAL_SEC = 10

const UNITS = { s: 1, m: 60, h: 3600, d: 86400 }
function bestUnit(sec) {
  if (sec % 86400 === 0) return 'd'
  if (sec % 3600 === 0) return 'h'
  if (sec % 60 === 0) return 'm'
  return 's'
}
function intervalToAmount(sec, unit) {
  return Math.round(sec / UNITS[unit])
}
function toSeconds(amount, unit) {
  return amount * UNITS[unit]
}
function formatRunDate(iso) {
  if (!iso) return '—'
  return localizedDateTime(new Date(iso), {
    day: '2-digit',
    month: 'short',
    hour: '2-digit',
    minute: '2-digit',
  })
}
function schedStatusDot(task) {
  if (!task.enabled) return 'dot-off'
  if (task.last_status === TASK_STATUS.RUNNING) return 'dot-running'
  if (task.last_status === TASK_STATUS.ERROR) return 'dot-error'
  if (task.last_status === TASK_STATUS.OK) return 'dot-ok'
  return 'dot-idle'
}
// Asked for, a task waits for the next turn of the scheduler: it is followed from there.
const isUnderWay = task =>
  task.run_requested || task.last_status === TASK_STATUS.RUNNING || Boolean(task.progress)
function schedIsDirty(task) {
  const ev = schedEditValues[task.key]
  if (!ev) return false
  return toSeconds(ev.amount, ev.unit) !== ev.savedSec
}

export function useParamsScheduler() {
  const { apiGet, apiFetch } = useApi()
  const { showToast } = useToast()
  const confirm = useConfirm()
  const { t } = useI18n()

  function formatSeconds(sec) {
    const unit = bestUnit(sec)
    return t(`scheduler.durationShort.${unit}`, { n: intervalToAmount(sec, unit) })
  }

  async function loadSched() {
    schedLoading.value = true
    try {
      const data = await apiGet('/api/scheduler/tasks')
      if (Array.isArray(data)) {
        schedTasks.value = data.map(task => ({
          ...task,
          // On a test instance the schedule of a held back task counts for nothing.
          enabled: task.enabled && !task.held_back,
          _running: isUnderWay(task),
        }))
        schedTasks.value.forEach(task => {
          const ev = schedEditValues[task.key]
          // Changed elsewhere: the field follows, unless the admin is typing in it.
          if (ev && (ev.savedSec === task.interval_sec || schedIsDirty(task))) return
          const unit = bestUnit(task.interval_sec)
          schedEditValues[task.key] = {
            unit,
            amount: intervalToAmount(task.interval_sec, unit),
            savedSec: task.interval_sec,
          }
        })
        if (schedTasks.value.some(isUnderWay)) startPolling()
      }
    } catch {
      /* silent: scheduler poll, retries on next tick */
    }
    schedLoading.value = false
  }

  /** Follows closely what is under way, until nothing is. */
  function startPolling() {
    // A load answered, or a launch timer firing, after the tab was left must not wake it up.
    if (!tabShown || pollEvery === TASKS_POLL_MS) return
    idleTurns = 0
    pollTasks(TASKS_POLL_MS)
  }
  function pollTasks(every) {
    stopTaskPolling()
    pollEvery = every
    pollTimer = setInterval(async () => {
      await loadSched()
      idleTurns = schedTasks.value.some(isUnderWay) ? 0 : idleTurns + 1
      if (pollEvery === TASKS_POLL_MS && idleTurns >= IDLE_TURNS_BEFORE_SLOWING)
        pollTasks(TASKS_IDLE_POLL_MS)
    }, every)
  }
  function stopTaskPolling() {
    clearInterval(pollTimer)
    pollEvery = 0
  }
  function stopPolling() {
    tabShown = false
    stopTaskPolling()
    if (cachesPollTimer) {
      clearInterval(cachesPollTimer)
      cachesPollTimer = null
    }
  }

  function startCachesPolling() {
    if (cachesPollTimer) return
    cachesPollTimer = setInterval(loadCaches, CACHES_POLL_MS)
  }

  // Null when the change failed: the reason is shown.
  async function schedSave(url, options) {
    try {
      const res = await apiFetch(url, options)
      return await res.json()
    } catch (e) {
      console.error('[useParamsScheduler.schedSave]', e)
      const text = resolveApiError(e?.message, 'common.apiError.saveFailed')
      if (text) showToast(text, TOAST_TYPE.ERR)
      return null
    }
  }

  async function schedToggle(task) {
    const newVal = !task.enabled
    const data = await schedSave(`/api/scheduler/tasks/${task.key}`, {
      method: 'PATCH',
      body: JSON.stringify({ enabled: newVal }),
    })
    if (data?.success) {
      task.enabled = newVal
      showToast(newVal ? t('scheduler.enabled') : t('scheduler.disabled'), TOAST_TYPE.OK)
    }
  }

  async function schedSaveInterval(task) {
    const ev = schedEditValues[task.key]
    if (!ev) return
    const sec = toSeconds(ev.amount, ev.unit)
    if (sec < MIN_INTERVAL_SEC) {
      showToast(t('scheduler.minInterval'), TOAST_TYPE.ERR)
      return
    }
    const data = await schedSave(`/api/scheduler/tasks/${task.key}`, {
      method: 'PATCH',
      body: JSON.stringify({ interval_sec: sec }),
    })
    if (data?.success) {
      task.interval_sec = sec
      ev.savedSec = sec
      showToast(t('scheduler.intervalSaved'), TOAST_TYPE.OK)
    }
  }

  async function schedReset(task) {
    const data = await schedSave(`/api/scheduler/tasks/${task.key}/reset`, { method: 'POST' })
    if (data?.success) {
      task.interval_sec = data.interval_sec
      const unit = bestUnit(data.interval_sec)
      schedEditValues[task.key] = {
        unit,
        amount: intervalToAmount(data.interval_sec, unit),
        savedSec: data.interval_sec,
      }
      showToast(t('scheduler.resetDone'), TOAST_TYPE.OK)
    }
  }

  async function schedRunNow(task) {
    const label = task.label_key ? t(task.label_key, task.label) : task.label
    const request = { method: 'POST' }
    if (task.held_back) {
      const confirmed = await confirm({
        title: t('scheduler.confirmRun.title'),
        message: t('scheduler.confirmRun.message', { label }),
        variant: 'warn',
        confirmLabel: t('scheduler.confirmRun.confirm'),
      })
      if (!confirmed) return
      request.body = JSON.stringify({ confirmed })
    }
    task._running = true
    try {
      const res = await apiFetch(`/api/scheduler/tasks/${task.key}/run`, request)
      const data = await res.json()
      if (data.success) {
        showToast(t('scheduler.launched', { label }), TOAST_TYPE.OK)
        setTimeout(() => {
          loadSched()
          startPolling()
        }, LAUNCH_RELOAD_DELAY_MS)
      }
    } catch (e) {
      console.error('[useParamsScheduler.schedRunNow] failed to trigger task', e)
      const text = resolveApiError(e?.message, 'common.apiError.submitFailed')
      if (text) showToast(text, TOAST_TYPE.ERR)
    }
    setTimeout(() => {
      task._running = false
    }, RUN_BUTTON_BUSY_MS)
  }

  function schedOnAmountChange(key, val) {
    if (schedEditValues[key]) schedEditValues[key].amount = +val
  }
  function schedOnUnitChange(key, unit) {
    const ev = schedEditValues[key]
    if (!ev) return
    const oldSec = toSeconds(ev.amount, ev.unit)
    ev.unit = unit
    ev.amount = intervalToAmount(oldSec, unit) || 1
  }

  // Each time the tab is shown: what it displayed may be long out of date, and a
  // load that finds a task running goes back to following it.
  function resumePolling() {
    tabShown = true
    pollTasks(TASKS_IDLE_POLL_MS)
    loadSched()
    loadCaches()
    // Keep the cache readout fresh while the tab is shown — the
    // setInterval is cleared on unmount/deactivate via stopPolling().
    startCachesPolling()
  }

  // The admin panel renders one row per in-memory cache the backend
  // exposes via /api/scheduler/caches.
  async function loadCaches() {
    schedCachesLoading.value = true
    try {
      const data = await apiGet('/api/scheduler/caches')
      if (Array.isArray(data?.items)) schedCaches.value = data.items
    } catch {
      /* silent — admin readout, no toast spam */
    }
    schedCachesLoading.value = false
  }

  async function schedClearCache(cache) {
    try {
      const res = await apiFetch(`/api/scheduler/caches/${cache.id}/clear`, { method: 'POST' })
      const data = await res.json()
      if (data.success) {
        showToast(t('scheduler.cacheCleared', { name: cache.name }), TOAST_TYPE.OK)
        await loadCaches()
      }
    } catch (e) {
      console.error('[useParamsScheduler.schedClearCache] failed', e)
      showToast(t('common.apiError.submitFailed'), TOAST_TYPE.ERR)
    }
  }

  return {
    schedTasks,
    schedCaches,
    schedLoading,
    schedCachesLoading,
    schedEditValues,
    intervalToAmount,
    formatSeconds,
    formatRunDate,
    schedStatusDot,
    schedIsDirty,
    loadSched,
    loadCaches,
    resumePolling,
    startPolling,
    stopPolling,
    schedToggle,
    schedSaveInterval,
    schedReset,
    schedRunNow,
    schedClearCache,
    schedOnAmountChange,
    schedOnUnitChange,
  }
}

/**
 * When a member's phone may be told: their quiet hours and their one summary a day, saved
 * as soon as they are moved.
 */
import { computed, onScopeDispose, ref } from 'vue'
import { resolveApiError, useApi } from '@/composables/useApi'
import { useToast } from '@/composables/useToast'
import { TOAST_TYPE } from '@/constants/toast'
import { isWithin } from '@/utils/portal/quietHours'

const TIMING_URL = '/api/portal/notification-settings/timing'
// An hour being typed goes through others on its way: the last one is the one meant.
const HOUR_SETTLES_MS = 800
const QUIET_HOURS = ['quiet_from', 'quiet_until']

export function useNotificationTiming() {
  const { apiGet, apiPatch } = useApi()
  const { showToast } = useToast()
  const timing = ref(null)
  const loading = ref(true)
  const failed = ref(false)

  // What the server holds, and what it has not been told yet.
  let held = {}
  const waiting = {}
  let saving = false
  let settling = null

  /** The quiet hours end as they start, which the server would refuse: they alone wait. */
  const clash = computed(
    () => Boolean(timing.value) && timing.value.quiet_from === timing.value.quiet_until,
  )
  /** The summary was picked in the quiet hours, so it waits for their end, once they have one. */
  const summaryWaits = computed(() => {
    const { quiet_enabled, quiet_from, quiet_until, summary_at } = timing.value ?? {}
    return Boolean(quiet_enabled) && !clash.value && isWithin(quiet_from, quiet_until, summary_at)
  })

  async function load() {
    loading.value = true
    failed.value = false
    try {
      held = await apiGet(TIMING_URL)
      timing.value = { ...held }
    } catch (err) {
      console.error('[useNotificationTiming.load]', err)
      failed.value = true
    } finally {
      loading.value = false
    }
  }

  /** Take what the server can be told now out of what waits. */
  function takeSendable() {
    const fields = Object.keys(waiting).filter(
      field => !clash.value || !QUIET_HOURS.includes(field),
    )
    const sent = Object.fromEntries(fields.map(field => [field, waiting[field]]))
    fields.forEach(field => delete waiting[field])
    return sent
  }

  // One request at a time, with whatever changed during the one before: two at once could
  // land in the wrong order.
  async function save() {
    clearTimeout(settling)
    if (saving) return
    saving = true
    let sent
    while (Object.keys((sent = takeSendable())).length) {
      try {
        held = await apiPatch(TIMING_URL, sent)
      } catch (err) {
        console.error('[useNotificationTiming.save]', err)
        showToast(
          resolveApiError(err.message, 'portal.notificationTiming.saveFailed'),
          TOAST_TYPE.ERR,
        )
      }
      // Refused, it goes back to what the server holds; changed again meanwhile, it has
      // another try coming.
      timing.value = { ...held, ...waiting }
    }
    saving = false
  }

  function change(field, value) {
    timing.value[field] = value
    waiting[field] = value
  }

  function turn(field, on) {
    change(field, on)
    // Turned off, its hours are hidden: two that clash could no longer be put right.
    if (field === 'quiet_enabled' && !on && clash.value) {
      QUIET_HOURS.forEach(hour => {
        delete waiting[hour]
        timing.value[hour] = held[hour]
      })
    }
    save()
  }

  function pickHour(field, hour) {
    change(field, hour)
    clearTimeout(settling)
    settling = setTimeout(save, HOUR_SETTLES_MS)
  }

  // Leaving the page right after picking an hour does not lose it.
  onScopeDispose(save)

  return { timing, loading, failed, clash, summaryWaits, load, turn, pickHour }
}

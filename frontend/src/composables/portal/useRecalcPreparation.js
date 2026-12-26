import { ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { resolveApiError, useApi } from '@/composables/useApi'
import { useConfirm } from '@/composables/useConfirm'
import { useToast } from '@/composables/useToast'
import { TOAST_TYPE } from '@/constants/toast'

const MAINTENANCE_URL = '/api/portal/admin/maintenance'
const SERIES_SCAN_URL = '/api/scheduler/tasks/watchlist_scan/run'

/**
 * What can be done from the list « Before launching », without leaving it. `onDone` is called after
 * each, that answers whether it went through.
 */
export function useRecalcPreparation(onDone) {
  const { t } = useI18n()
  const { apiPatch, apiPost } = useApi()
  const { showToast } = useToast()
  const mkConfirm = useConfirm()

  const text = key => t(`portal.admin.debug.recalc.readiness.${key}`)
  const isBusy = ref(false)
  // The scan only begins a moment later, and lasts: until its answer, the line says it was asked for.
  const isScanAsked = ref(false)

  async function send(name, question) {
    isBusy.value = true
    try {
      await question()
      return true
    } catch (err) {
      console.error(`[useRecalcPreparation.${name}]`, err)
      showToast(resolveApiError(err.message, 'portal.admin.debug.errorGeneric'), TOAST_TYPE.ERR)
      return false
    } finally {
      isBusy.value = false
      onDone()
    }
  }

  async function closePortal() {
    const ok = await mkConfirm({
      title: text('portalConfirm'),
      message: text('portalConfirmTold'),
      variant: 'warn',
      confirmLabel: text('portalClose'),
    })
    return ok && send('closePortal', () => apiPatch(MAINTENANCE_URL, { enabled: true }))
  }

  async function scanSeries() {
    isScanAsked.value = await send('scanSeries', () => apiPost(SERIES_SCAN_URL, {}))
    return isScanAsked.value
  }

  return { isBusy, isScanAsked, closePortal, scanSeries }
}

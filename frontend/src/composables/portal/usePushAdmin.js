/**
 * The state of the push chain, as the administrator's screen reads it.
 *
 * Separate from `usePushDevice`, which speaks for the one browser the member is
 * using: this one speaks for the whole instance, and only an administrator is
 * served it.
 */
import { ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useApi } from '@/composables/useApi'
import { useToast } from '@/composables/useToast'
import { TOAST_TYPE } from '@/constants/toast'

const STATUS_URL = '/api/portal/push/status'

export function usePushAdmin() {
  const { apiGet } = useApi()
  const { t } = useI18n()
  const { showToast } = useToast()
  const status = ref(null)
  const loading = ref(false)

  /** Whether the instance holds its keys, its contact, and how many devices. */
  async function loadStatus() {
    loading.value = true
    try {
      status.value = await apiGet(STATUS_URL)
    } catch (e) {
      console.error('[usePushAdmin.loadStatus]', e)
      status.value = null
      showToast(t('common.networkError'), TOAST_TYPE.ERR)
    } finally {
      loading.value = false
    }
  }

  return { status, loading, loadStatus }
}

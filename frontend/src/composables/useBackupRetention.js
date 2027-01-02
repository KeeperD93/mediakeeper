import { ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useApi } from '@/composables/useApi'
import { useToast } from '@/composables/useToast'
import {
  BACKUP_RETENTION_MAX_COUNT,
  BACKUP_RETENTION_MAX_DAYS,
  BACKUP_RETENTION_MODE,
} from '@/constants/backup'
import { TOAST_TYPE } from '@/constants/toast'

const retentionMode = ref(BACKUP_RETENTION_MODE.DAYS)
const retentionDays = ref(30)
const retentionCount = ref(10)
const keepLastComplete = ref(true)

/** Which backups stay. `showFailure(where, error, fallbackKey)` tells a refusal. */
export function useBackupRetention(showFailure) {
  const { apiFetch } = useApi()
  const { showToast } = useToast()
  const { t } = useI18n()

  /** Show what the server applies, as `/api/backup/info` gives it. */
  function readRetention({ retention_days: days, keep_last_complete: keep }) {
    if (days === 0) retentionMode.value = BACKUP_RETENTION_MODE.OFF
    else if (days < 0) {
      retentionMode.value = BACKUP_RETENTION_MODE.COUNT
      retentionCount.value = Math.abs(days)
    } else {
      retentionMode.value = BACKUP_RETENTION_MODE.DAYS
      retentionDays.value = days
    }
    keepLastComplete.value = keep
  }

  function onRetentionModeChange(mode) {
    retentionMode.value = mode
  }

  async function saveRetention() {
    let days = 0
    if (retentionMode.value !== BACKUP_RETENTION_MODE.OFF) {
      // The server refuses anything outside the screen's range: say which one.
      const byDays = retentionMode.value === BACKUP_RETENTION_MODE.DAYS
      const value = byDays ? retentionDays.value : retentionCount.value
      const max = byDays ? BACKUP_RETENTION_MAX_DAYS : BACKUP_RETENTION_MAX_COUNT
      if (!Number.isInteger(value) || value < 1 || value > max) {
        const key = byDays ? 'backup.retentionDaysRange' : 'backup.retentionCountRange'
        showToast(t(key, { max }), TOAST_TYPE.ERR)
        return
      }
      days = byDays ? value : -value
    }
    try {
      const res = await apiFetch('/api/backup/retention', {
        method: 'POST',
        body: JSON.stringify({ days, keep_last_complete: keepLastComplete.value }),
      })
      if (res) showToast(t('backup.retentionSaved'), TOAST_TYPE.OK)
    } catch (e) {
      showFailure('saveRetention', e, 'backup.retentionSaveFailed')
    }
  }

  return {
    retentionMode,
    retentionDays,
    retentionCount,
    keepLastComplete,
    readRetention,
    onRetentionModeChange,
    saveRetention,
  }
}

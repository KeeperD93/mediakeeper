import { ref, computed } from 'vue'
import { resolveApiError, useApi } from '@/composables/useApi'
import { useToast } from '@/composables/useToast'
import { TOAST_TYPE } from '@/constants/toast'
import {
  BACKUP_KEY_MISMATCH,
  BACKUP_RETENTION_MAX_COUNT,
  BACKUP_RETENTION_MAX_DAYS,
  BACKUP_RETENTION_MODE,
} from '@/constants/backup'
import { useI18n } from 'vue-i18n'
import { useConfirm } from '@/composables/useConfirm'
import { formatBackupDate } from '@/utils/backupFormat'
import { formatBytes } from '@/utils/bytes'

const backupInfo = ref(null)
const backupLoading = ref(false)
const backupCreating = ref(false)
const backupRestoring = ref(null)
const backupDirs = ref([])
const backupDirInput = ref('/data/backups')
const retentionMode = ref(BACKUP_RETENTION_MODE.DAYS)
const retentionDays = ref(30)
const retentionCount = ref(10)
// Same parts as the scheduled backup (DEFAULT_COMPONENTS on the server), in
// the order the screen lists them: the optional log files last.
const selectedComponents = ref({
  settings: true,
  preferences: true,
  scheduler: true,
  watchlist: true,
  pg_dump: true,
  logs: false,
})
const backupDirLocked = computed(() => !!backupInfo.value?.backup_dir_locked)
let loadedOnce = false
// Long enough to read the database restore notice and its pointer to the docs.
const RESTORE_NOTICE_MS = 10000
// A restore refused for its encryption key gives steps to follow.
const UNTIL_DISMISSED = 0

export function useParamsBackup() {
  const { apiGet, apiFetch } = useApi()
  const { showToast } = useToast()
  const { t } = useI18n()
  const mkConfirm = useConfirm()

  const COMPONENT_LABELS = computed(() => ({
    settings: t('backup.compSettings'),
    preferences: t('backup.compPreferences'),
    scheduler: t('backup.compScheduler'),
    watchlist: t('backup.compWatchlist'),
    logs: t('backup.compLogs'),
    pg_dump: t('backup.compPgDump'),
  }))

  // The server's code names the failure (backup not found, invalid archive…);
  // without one (no answer, bare status), the action says what failed.
  function showFailure(where, e, fallbackKey) {
    console.error(`[useParamsBackup.${where}]`, e)
    const message = resolveApiError(e?.message, fallbackKey)
    if (e?.message === BACKUP_KEY_MISMATCH) showToast(message, TOAST_TYPE.ERR, UNTIL_DISMISSED)
    else showToast(message, TOAST_TYPE.ERR)
  }

  // True once the backups and their settings are on screen.
  async function loadBackupInfo() {
    backupLoading.value = true
    try {
      const data = await apiGet('/api/backup/info')
      if (!data) return false
      backupInfo.value = data
      backupDirInput.value = data.backup_dir || '/data/backups'
      if (data.retention_days === 0) retentionMode.value = BACKUP_RETENTION_MODE.OFF
      else if (data.retention_days < 0) {
        retentionMode.value = BACKUP_RETENTION_MODE.COUNT
        retentionCount.value = Math.abs(data.retention_days)
      } else {
        retentionMode.value = BACKUP_RETENTION_MODE.DAYS
        retentionDays.value = data.retention_days
      }
      return true
    } catch (e) {
      showFailure('loadBackupInfo', e, 'common.apiError.loadFailed')
      return false
    } finally {
      backupLoading.value = false
    }
  }

  async function loadBackupDirs() {
    try {
      const data = await apiGet('/api/backup/directories')
      if (Array.isArray(data)) backupDirs.value = data
    } catch (e) {
      // Only the folder suggestions are missing: log it, no toast.
      console.error('[useParamsBackup.loadBackupDirs]', e)
    }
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
        body: JSON.stringify({ days }),
      })
      if (res) showToast(t('backup.retentionSaved'), TOAST_TYPE.OK)
    } catch (e) {
      showFailure('saveRetention', e, 'backup.retentionSaveFailed')
    }
  }

  async function changeBackupDir(dir) {
    try {
      const res = await apiFetch('/api/backup/set-directory', {
        method: 'POST',
        body: JSON.stringify({ path: dir }),
      })
      if (!res) return
      showToast(t('backup.dirChanged'), TOAST_TYPE.OK)
      await loadBackupInfo()
    } catch (e) {
      // BACKUP_PATH lock returns a dedicated code: say why the directory is
      // locked rather than that the change failed.
      if (e?.message === 'backup_directory_locked') {
        showToast(t('backup.dirLocked'), TOAST_TYPE.ERR)
        return
      }
      showFailure('changeBackupDir', e, 'backup.dirChangeFailed')
    }
  }

  async function createBackup() {
    backupCreating.value = true
    try {
      const res = await apiFetch('/api/backup/create', {
        method: 'POST',
        body: JSON.stringify({ components: selectedComponents.value, label: '' }),
      })
      if (!res) return
      const data = await res.json()
      // The archive exists but lacks the parts whose export failed: name them,
      // and say when retention now waits for a complete backup.
      const missing = (data.failed_components || []).map(c => COMPONENT_LABELS.value[c] || c)
      if (missing.length) {
        const key = data.retention_skipped
          ? 'backup.createdIncompleteNoRetention'
          : 'backup.createdIncomplete'
        showToast(t(key, { parts: missing.join(', ') }), TOAST_TYPE.WARN)
      } else {
        showToast(t('backup.created'), TOAST_TYPE.OK)
      }
      await loadBackupInfo()
    } catch (e) {
      showFailure('createBackup', e, 'common.apiError.backup_create_failed')
    } finally {
      backupCreating.value = false
    }
  }

  function downloadBackup(filename) {
    window.open('/api/backup/download/' + filename, '_blank')
  }

  async function deleteBackup(filename) {
    const ok = await mkConfirm({
      title: t('common.confirmTitle.delete'),
      message: t('backup.deleteConfirm'),
      variant: 'danger',
      confirmLabel: t('common.delete'),
    })
    if (!ok) return
    try {
      const res = await apiFetch('/api/backup/' + filename, { method: 'DELETE' })
      if (!res) return
      showToast(t('backup.deleted'), TOAST_TYPE.OK)
      await loadBackupInfo()
    } catch (e) {
      showFailure('deleteBackup', e, 'common.apiError.deleteFailed')
    }
  }

  async function restoreBackup(filename) {
    const ok = await mkConfirm({
      title: t('common.confirmTitle.restore'),
      message: t('backup.restoreConfirm'),
      variant: 'warn',
    })
    if (!ok) return
    backupRestoring.value = filename
    try {
      const res = await apiFetch('/api/backup/restore', {
        method: 'POST',
        body: JSON.stringify({ filename, components: selectedComponents.value }),
      })
      if (res) showRestoreResult((await res.json()).results)
    } catch (e) {
      showFailure('restoreBackup', e, 'common.apiError.backup_restore_failed')
    } finally {
      backupRestoring.value = null
    }
  }

  async function uploadRestore(e) {
    const file = e.target.files[0]
    if (!file) return
    const isJson = file.name.endsWith('.json')
    const fd = new FormData()
    fd.append('file', file)
    fd.append('components', JSON.stringify(selectedComponents.value))
    try {
      const endpoint = isJson ? '/api/backup/upload-restore-json' : '/api/backup/upload-restore'
      const res = await apiFetch(endpoint, { method: 'POST', body: fd })
      if (!res) return
      showRestoreResult((await res.json()).results)
      await loadBackupInfo()
    } catch (err) {
      showFailure('uploadRestore', err, 'common.apiError.backup_restore_failed')
    } finally {
      e.target.value = ''
    }
  }

  // Name what the restore brought back: a ticked part the archive does not
  // hold is skipped. The database is never replayed here (manual procedure).
  function showRestoreResult(results) {
    const restored = Object.entries(results || {})
      .filter(([, status]) => status === 'ok')
      .map(([part]) => COMPONENT_LABELS.value[part] || part)
    if (restored.length) {
      showToast(t('backup.restoredParts', { parts: restored.join(', ') }), TOAST_TYPE.OK)
    } else {
      showToast(t('backup.restoredNothing'), TOAST_TYPE.WARN)
    }
    const skipped = results?.secrets_skipped
    if (skipped) {
      showToast(
        t('backup.restoreSecretsSkipped', { n: skipped }, skipped),
        TOAST_TYPE.WARN,
        RESTORE_NOTICE_MS,
      )
    }
    if (selectedComponents.value.pg_dump) {
      showToast(t('backup.restoreNoDatabase'), TOAST_TYPE.WARN, RESTORE_NOTICE_MS)
    }
  }

  async function ensureLoaded() {
    if (loadedOnce) return
    loadedOnce = true
    const [loaded] = await Promise.all([loadBackupInfo(), loadBackupDirs()])
    // A failed first load must not stick: the next visit tries again.
    if (!loaded) loadedOnce = false
  }

  return {
    backupInfo,
    backupLoading,
    backupCreating,
    backupRestoring,
    backupDirs,
    backupDirInput,
    backupDirLocked,
    retentionMode,
    retentionDays,
    retentionCount,
    selectedComponents,
    COMPONENT_LABELS,
    formatSize: formatBytes,
    formatBackupDate,
    ensureLoaded,
    loadBackupInfo,
    loadBackupDirs,
    onRetentionModeChange,
    saveRetention,
    changeBackupDir,
    createBackup,
    downloadBackup,
    deleteBackup,
    restoreBackup,
    uploadRestore,
  }
}

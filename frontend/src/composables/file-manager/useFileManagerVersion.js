/** Which version of the media manager this account opens, kept with its preferences. */
import { ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useApi } from '@/composables/useApi'
import { useToast } from '@/composables/useToast'
import { FILE_MANAGER_VERSION } from '@/constants/fileManager'
import { TOAST_TYPE } from '@/constants/toast'

const KEPT_AS = 'mk_file_manager'
const isKnown = value => Object.values(FILE_MANAGER_VERSION).includes(value)

// What this browser opened last: the page does not wait for the account to show something.
const version = ref(readKept())
let wasAsked = false
let wasChosen = false

function readKept() {
  try {
    const kept = localStorage.getItem(KEPT_AS)
    return isKnown(kept) ? kept : FILE_MANAGER_VERSION.CLASSIC
  } catch {
    return FILE_MANAGER_VERSION.CLASSIC
  }
}

function keep(value) {
  version.value = value
  try {
    localStorage.setItem(KEPT_AS, value)
  } catch {
    /* silent: a browser that keeps nothing asks the account each time */
  }
}

export function useFileManagerVersion() {
  const { apiGet, apiPost } = useApi()
  const { showToast } = useToast()
  const { t } = useI18n()

  /** The choice made on another browser, asked once for a visit. */
  async function loadVersion() {
    if (wasAsked) return
    wasAsked = true
    try {
      const { file_manager: chosen } = await apiGet('/api/auth/preferences')
      // One was chosen here meanwhile: this answer is older.
      if (isKnown(chosen) && !wasChosen) keep(chosen)
    } catch (e) {
      wasAsked = false
      console.error('[useFileManagerVersion.loadVersion]', e)
    }
  }

  async function openVersion(value) {
    wasChosen = true
    keep(value)
    try {
      await apiPost('/api/auth/preferences', { file_manager: value })
    } catch (e) {
      // It is open all the same: only the other browsers will not know.
      console.error('[useFileManagerVersion.openVersion]', e)
      showToast(t('fileManager.version.notKept'), TOAST_TYPE.WARN)
    }
  }

  return { version, loadVersion, openVersion }
}

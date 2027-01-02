/** Which version of the media manager this account opens, and whether it was shown around: kept with its preferences. */
import { ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useApi } from '@/composables/useApi'
import { useToast } from '@/composables/useToast'
import { FILE_MANAGER_VERSION } from '@/constants/fileManager'
import { TOAST_TYPE } from '@/constants/toast'

const KEPT_AS = 'mk_file_manager'
const TOUR_KEPT_AS = 'mk_file_manager_tour'
const isKnown = value => Object.values(FILE_MANAGER_VERSION).includes(value)

// What this browser opened last: the page does not wait for the account to show something.
const version = ref(readKept())
let wasAsked = false
let wasChosen = false
// Shown once by itself. ``null`` until the account says whether it was: better late than twice.
const wasShownAround = ref(readShown() || null)

function readShown() {
  try {
    return localStorage.getItem(TOUR_KEPT_AS) === 'true'
  } catch {
    return false
  }
}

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
      const { file_manager: chosen, file_manager_tour: wasShown } =
        await apiGet('/api/auth/preferences')
      wasShownAround.value ??= wasShown === true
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

  async function keepShownAround() {
    if (wasShownAround.value) return
    wasShownAround.value = true
    try {
      localStorage.setItem(TOUR_KEPT_AS, 'true')
    } catch {
      /* silent: the account still knows */
    }
    try {
      await apiPost('/api/auth/preferences', { file_manager_tour: true })
    } catch (e) {
      // Nothing to tell: at worst, another browser shows the tour once more.
      console.warn('[useFileManagerVersion.keepShownAround]', e)
    }
  }

  return { version, loadVersion, openVersion, wasShownAround, keepShownAround }
}

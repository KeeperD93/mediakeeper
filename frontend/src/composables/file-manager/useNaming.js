/** How files are named, the same for every administrator: read once, saved as a whole. */
import { ref } from 'vue'
import { useApi } from '@/composables/useApi'
import { useToast } from '@/composables/useToast'
import { mediaManagerFailureMessage } from '@/composables/mediaManagerErrors'
import i18n from '@/i18n'
import { TOAST_TYPE } from '@/constants/toast'
import { forgetInBrowser, givenByBrowser } from './browserNaming'

const ROUTE = '/api/media/naming'
const CHANGED = 'naming_changed'
const NOT_SAFE = 'naming_rule_not_safe'

/** ``naming`` holds the settings, ``null`` until they are read: the server then uses its own. */
export function useNaming(naming = ref(null)) {
  const { apiGet, apiPut } = useApi()
  const { showToast } = useToast()

  const fail = (where, e) => {
    console.error(`[useNaming.${where}]`, e)
    showToast(mediaManagerFailureMessage(e), TOAST_TYPE.ERR)
  }

  async function loadNaming() {
    try {
      naming.value = await apiGet(ROUTE)
    } catch (e) {
      fail('loadNaming', e)
      return
    }
    await takeOver()
  }

  const save = changes =>
    apiPut(ROUTE, { settings: { ...naming.value, ...changes }, replaces: naming.value })

  async function takeOver() {
    try {
      const given = givenByBrowser(naming.value)
      if (given) {
        naming.value = await save(given).catch(e => {
          if (e.message !== NOT_SAFE) throw e
          return save({ ...given, rules: given.rules.filter(rule => !rule.is_expression) })
        })
        showToast(i18n.global.t('fileManager.model.takenOver'), TOAST_TYPE.INFO, 8000)
      }
      forgetInBrowser()
    } catch (e) {
      // Nothing is lost: the next visit tries again.
      console.warn('[useNaming.takeOver]', e)
    }
  }

  /** Change some of these settings, in place of those shown. ``false`` when the server refuses. */
  async function saveNaming(changes) {
    try {
      naming.value = await save(changes)
      return true
    } catch (e) {
      fail('saveNaming', e)
      // The message says that theirs are shown.
      if (e.message === CHANGED) await loadNaming()
      return false
    }
  }

  return { naming, loadNaming, saveNaming }
}

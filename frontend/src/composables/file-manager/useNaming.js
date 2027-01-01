/** How files are named, the same for every administrator: read once, saved as a whole. */
import { ref } from 'vue'
import { useApi } from '@/composables/useApi'
import { useToast } from '@/composables/useToast'
import { mediaManagerFailureMessage } from '@/composables/mediaManagerErrors'
import { TOAST_TYPE } from '@/constants/toast'

const ROUTE = '/api/media/naming'
const CHANGED = 'naming_changed'

export function useNaming() {
  const { apiGet, apiPut } = useApi()
  const { showToast } = useToast()
  // ``null`` until they are read: the server then uses its own.
  const naming = ref(null)

  const fail = (where, e) => {
    console.error(`[useNaming.${where}]`, e)
    showToast(mediaManagerFailureMessage(e), TOAST_TYPE.ERR)
  }

  async function loadNaming() {
    try {
      naming.value = await apiGet(ROUTE)
    } catch (e) {
      fail('loadNaming', e)
    }
  }

  /** Change some of these settings, in place of those shown. ``false`` when the server refuses. */
  async function saveNaming(changes) {
    try {
      const settings = { ...naming.value, ...changes }
      naming.value = await apiPut(ROUTE, { settings, replaces: naming.value })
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

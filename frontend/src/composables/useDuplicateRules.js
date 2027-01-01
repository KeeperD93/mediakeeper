import { ref, watch } from 'vue'
import { resolveScopedError, useApi } from '@/composables/useApi'
import { useToast } from '@/composables/useToast'
import { TOAST_TYPE } from '@/constants/toast'

const RULES_URL = '/api/duplicates/rules'
const RULES_CHANGED = 'rules_changed'
// Where each browser kept its own before the server held them for all.
const FORMER_RULES_KEY = 'mk_doublon_rules'

function formerRules() {
  try {
    return JSON.parse(localStorage.getItem(FORMER_RULES_KEY)) ?? []
  } catch {
    return []
  }
}

/** The rules of the Duplicates page, read from the server and saved as they change. */
export function useDuplicateRules() {
  const { apiGet, apiPut } = useApi()
  const { showToast } = useToast()

  const rules = ref([])
  // null until answered: rules that were not read must not be written over.
  const rulesRead = ref(null)
  let held = null

  async function loadRules() {
    try {
      held = (await apiGet(RULES_URL)).rules
      // A copy, or a change would reach both and pass for none. Nobody saved any yet: those
      // of this browser become the rules of all.
      rules.value = held?.map(rule => ({ ...rule })) ?? formerRules()
      if (held) localStorage.removeItem(FORMER_RULES_KEY)
      rulesRead.value = true
    } catch (e) {
      console.error('[useDuplicateRules.loadRules]', e)
      rulesRead.value = false
    }
  }

  async function save() {
    const next = rules.value.map(({ field, value }) => ({ field, value: value ?? '' }))
    if (JSON.stringify(next) === JSON.stringify(held ?? [])) return
    try {
      held = (await apiPut(RULES_URL, { rules: next, replaces: held })).rules
      localStorage.removeItem(FORMER_RULES_KEY)
    } catch (e) {
      console.error('[useDuplicateRules.save]', e)
      showToast(
        resolveScopedError('duplicates.errors', e.message, 'duplicates.rulesNotSaved'),
        TOAST_TYPE.ERR,
      )
      if (e.message === RULES_CHANGED) await loadRules()
    }
  }
  // One at a time, in the order of the changes.
  let saving = Promise.resolve()
  watch(rules, () => (saving = saving.then(save)), { deep: true })

  return { rules, rulesRead, loadRules }
}

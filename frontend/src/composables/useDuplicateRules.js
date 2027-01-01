import { ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { resolveScopedError, useApi } from '@/composables/useApi'
import { useToast } from '@/composables/useToast'
import { TOAST_TYPE } from '@/constants/toast'

const RULES_URL = '/api/duplicates/rules'
const RULES_CHANGED = 'rules_changed'
// Where each browser kept its own before the server held them for all.
const FORMER_RULES_KEY = 'mk_doublon_rules'

const asSent = ({ field, value }) => ({ field, value: value ?? '' })
const sameRules = (a, b) => JSON.stringify(a) === JSON.stringify(b)

function formerRules() {
  try {
    const former = JSON.parse(localStorage.getItem(FORMER_RULES_KEY))
    return Array.isArray(former) ? former.map(asSent) : []
  } catch {
    return []
  }
}

/** The rules of the Duplicates page, read from the server and saved as they change. */
export function useDuplicateRules() {
  const { apiGet, apiPut } = useApi()
  const { showToast } = useToast()
  const { t } = useI18n()

  const rules = ref([])
  // null until answered: rules that were not read must not be written over.
  const rulesRead = ref(null)
  let held = null

  async function loadRules() {
    try {
      held = (await apiGet(RULES_URL)).rules
      // A copy, or a change would reach both and pass for none. Nobody saved any yet: those
      // of this browser become the rules of all.
      const former = formerRules()
      rules.value = held?.map(rule => ({ ...rule })) ?? former
      if (held) {
        localStorage.removeItem(FORMER_RULES_KEY)
        if (former.length && !sameRules(former, held))
          showToast(t('duplicates.rulesReplaced'), TOAST_TYPE.WARN, 12000)
      }
      rulesRead.value = true
    } catch (e) {
      console.error('[useDuplicateRules.loadRules]', e)
      rulesRead.value = false
    }
  }

  async function save() {
    const next = rules.value.map(asSent)
    if (sameRules(next, held ?? [])) return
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

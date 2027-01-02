/** How files are named, the same for every administrator: read once, saved as a whole. */
import { ref } from 'vue'
import { useApi } from '@/composables/useApi'
import { useToast } from '@/composables/useToast'
import { mediaManagerFailureMessage } from '@/composables/mediaManagerErrors'
import i18n from '@/i18n'
import { TOAST_TYPE } from '@/constants/toast'
import { forgetInBrowser, givenByBrowser, isSameRule } from './browserNaming'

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

  /** Save what a browser gives. Of its expressions, those the server refuses are left out, and told. */
  async function give(given) {
    try {
      naming.value = await save(given)
      return []
    } catch (e) {
      if (e.message !== NOT_SAFE) throw e
    }
    const isNew = rule => !naming.value.rules.some(one => isSameRule(one, rule))
    const expressions = given.rules.filter(rule => rule.is_expression && isNew(rule))
    const refused = []
    naming.value = await save({
      ...given,
      rules: given.rules.filter(rule => !expressions.includes(rule)),
    })
    for (const rule of expressions) {
      try {
        naming.value = await save({ rules: [...naming.value.rules, rule] })
      } catch (e) {
        if (e.message !== NOT_SAFE) throw e
        refused.push(rule.find)
      }
    }
    return refused
  }

  async function takeOver() {
    const { t } = i18n.global
    try {
      const found = givenByBrowser(naming.value, t('fileManager.model.fromBrowser'))
      if (found) {
        const refused = await give(found.given)
        const said = ['takenOver', ...found.said].map(key => t(`fileManager.model.${key}`))
        if (refused.length)
          said.push(t('fileManager.model.notTaken', { found: refused.join(' · ') }, refused.length))
        showToast(said.join(' '), refused.length ? TOAST_TYPE.WARN : TOAST_TYPE.INFO, 12000)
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

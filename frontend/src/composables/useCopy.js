import { onScopeDispose, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { useToast } from '@/composables/useToast'
import { TOAST_TYPE } from '@/constants/toast'
import { copyText } from '@/utils/clipboard'

const SHOWN_MS = 2000

/**
 * A "Copy" button. `copied` holds the key of what was just copied, `true` when there
 * is only one thing to copy, then goes back to `null`. A failure says so.
 */
export function useCopy() {
  const { t } = useI18n()
  const { showToast } = useToast()
  const copied = ref(null)
  let timer

  async function copy(text, key = true) {
    const done = await copyText(text)
    if (done) {
      copied.value = key
      clearTimeout(timer)
      timer = setTimeout(() => (copied.value = null), SHOWN_MS)
    } else {
      showToast(t('common.copyFailed'), TOAST_TYPE.ERR)
    }
    return done
  }

  onScopeDispose(() => clearTimeout(timer))
  return { copied, copy }
}

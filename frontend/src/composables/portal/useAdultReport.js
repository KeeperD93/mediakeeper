import { ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { resolveScopedError, useApi } from '@/composables/useApi'
import { useConfirm } from '@/composables/useConfirm'
import { useToast } from '@/composables/useToast'
import { ADULT_REPORT } from '@/constants/adultMarks'
import { TOAST_TYPE } from '@/constants/toast'

const SCOPE = 'portal.detail.adultReport'

/** Reports a title as adult once the viewer agreed to it. */
export function useAdultReport() {
  const { t } = useI18n()
  const { apiPost } = useApi()
  const { showToast } = useToast()
  const confirm = useConfirm()
  const sending = ref(false)

  /** What the server answered (`ADULT_REPORT`), or null: given up, or refused. */
  async function report(media, { isAdmin, canUndo }) {
    // An admin's report skips the queue: the dialog says it applies at once, and
    // whether they can take it back (that takes the admin area).
    const adminKey = canUndo ? 'admin' : 'adminNoUndo'
    const agreed = await confirm({
      title: t(`${SCOPE}.confirm.title`),
      message: t(`${SCOPE}.confirm.${isAdmin ? adminKey : 'member'}`, { title: media.title }),
      confirmLabel: t(`${SCOPE}.confirm.${isAdmin ? 'hide' : 'send'}`),
      variant: 'warn',
    })
    if (!agreed) return null
    sending.value = true
    try {
      const res = await apiPost('/api/portal/catalog/adult-report', {
        tmdb_id: media.tmdb_id,
        media_type: media.media_type,
      })
      if (!res) return null
      showToast(
        t(`${SCOPE}.done.${res.status}`),
        res.status === ADULT_REPORT.ALREADY_REVIEWED ? TOAST_TYPE.INFO : TOAST_TYPE.OK,
      )
      return res.status
    } catch (e) {
      console.error('[useAdultReport.report]', e)
      showToast(
        resolveScopedError(`${SCOPE}.errors`, e.message, `${SCOPE}.errors.failed`),
        TOAST_TYPE.ERR,
      )
      return null
    } finally {
      sending.value = false
    }
  }

  return { sending, report }
}

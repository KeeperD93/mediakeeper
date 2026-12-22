import { useI18n } from 'vue-i18n'
import { resolveApiError, useApi } from '@/composables/useApi'
import { useConfirm } from '@/composables/useConfirm'
import { useSubtitles } from '@/composables/useSubtitles'
import { useToast } from '@/composables/useToast'
import { SUBTITLE_EXISTS } from '@/constants/subtitles'
import { TOAST_TYPE } from '@/constants/toast'

const fileName = path => path.split(/[\\/]/).pop()

/** The subtitle files beside a video: none is replaced or deleted without a question. */
export function useSubtitleFiles() {
  const { t } = useI18n()
  const { apiPost } = useApi()
  const { showToast } = useToast()
  const { translateError } = useSubtitles()
  const mkConfirm = useConfirm()

  /** Resolves to the server's answer, ``null`` when the file in place is kept. */
  async function downloadSubtitle(body) {
    const d = await apiPost('/api/subtitles/download', body)
    if (d?.error !== SUBTITLE_EXISTS) return d
    const replace = await mkConfirm({
      title: t('subtitles.replaceTitle'),
      message: t('subtitles.replaceConfirm', { name: fileName(body.destination) }),
      variant: 'danger',
      confirmLabel: t('subtitles.replace'),
    })
    return replace ? apiPost('/api/subtitles/download', { ...body, overwrite: true }) : null
  }

  /** Resolves to whether the file was deleted. */
  async function deleteSubtitle(sub) {
    const confirmed = await mkConfirm({
      title: t('common.confirmTitle.delete'),
      message: t('subtitles.deleteConfirm', { name: fileName(sub.path) }),
      variant: 'danger',
      confirmLabel: t('common.delete'),
    })
    if (!confirmed) return false
    try {
      const d = await apiPost('/api/subtitles/delete', { path: sub.path })
      if (d?.success) showToast(t('common.success'), TOAST_TYPE.OK)
      else if (d) showToast(translateError(d.error), TOAST_TYPE.ERR)
      return !!d?.success
    } catch (e) {
      console.error('[useSubtitleFiles.deleteSubtitle]', e)
      showToast(resolveApiError(e.message, 'common.error'), TOAST_TYPE.ERR)
      return false
    }
  }

  return { downloadSubtitle, deleteSubtitle }
}

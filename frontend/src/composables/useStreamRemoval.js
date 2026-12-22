import { ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { resolveApiError, useApi } from '@/composables/useApi'
import { useConfirm } from '@/composables/useConfirm'
import { useSubtitles } from '@/composables/useSubtitles'
import { useToast } from '@/composables/useToast'
import { STREAM_TYPE } from '@/constants/subtitles'
import { TOAST_TYPE } from '@/constants/toast'

// What the server compares with the file before it removes a track.
const shownStream = s => ({
  index: s.index,
  type: s.type,
  language: s.language,
  title: s.track_title ?? s.title ?? '',
})

/**
 * Removing embedded tracks, for every screen that lists some: one question, all
 * the tracks of a file at once, and the copies kept of the original files.
 */
export function useStreamRemoval() {
  const { t } = useI18n()
  const { apiPost } = useApi()
  const { showToast } = useToast()
  const { translateError } = useSubtitles()
  const mkConfirm = useConfirm()

  const removing = ref(false)
  const backups = ref([])

  function streamLabel(s) {
    const kind = s.type === STREAM_TYPE.AUDIO ? 'subtitles.audioTrack' : 'subtitles.subtitleTrack'
    return [t(kind), s.language.toUpperCase(), s.title].filter(Boolean).join(' ')
  }

  function report(results) {
    const done = results.filter(r => r.success)
    if (done.length) {
      backups.value.push(...done.map(r => r.backup))
      const count = done.reduce((sum, r) => sum + r.removed_count, 0)
      showToast(t('subtitles.streamsRemoved', { count }), TOAST_TYPE.OK)
    }
    const failed = results.filter(r => r.error).map(r => r.error)
    for (const code of new Set(failed)) {
      const count = failed.filter(c => c === code).length
      const reason = translateError(code)
      showToast(t('subtitles.filesLeftAsIs', { count, reason }, count), TOAST_TYPE.ERR)
    }
  }

  /**
   * Remove tracks from ``files`` (``{ itemId, fileSize, streams }``) once accepted.
   * ``reload`` gets one result per file (none without an answer) and reads the
   * tracks again: until it is done, no other removal can start from the old list.
   */
  async function removeStreams(files, message, reload) {
    if (removing.value) return
    const confirmed = await mkConfirm({
      title: t('common.confirmTitle.remove'),
      message,
      variant: 'danger',
    })
    if (!confirmed || removing.value) return
    removing.value = true
    showToast(t('subtitles.removingStream'), TOAST_TYPE.INFO)
    let results = []
    try {
      const d = await apiPost('/api/subtitles/batch-remove-streams', {
        operations: files.map(({ itemId, fileSize, streams }) => ({
          item_id: itemId,
          file_size: fileSize,
          streams: streams.map(shownStream),
        })),
      })
      results = d?.results || []
      report(results)
    } catch (e) {
      console.error('[useStreamRemoval.removeStreams]', e)
      // ffmpeg may still be at work: a big file outlasts the patience of a proxy.
      showToast(resolveApiError(e.message, 'subtitles.removalUnconfirmed'), TOAST_TYPE.WARN)
    }
    try {
      await reload(results)
    } finally {
      removing.value = false
    }
  }

  return { removing, backups, streamLabel, removeStreams }
}

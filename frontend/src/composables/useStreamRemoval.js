import { ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { resolveApiError, useApi } from '@/composables/useApi'
import { useConfirm } from '@/composables/useConfirm'
import { useSubtitles } from '@/composables/useSubtitles'
import { useToast } from '@/composables/useToast'
import { REGION_LOST, STREAM_TYPE } from '@/constants/subtitles'
import { TOAST_TYPE } from '@/constants/toast'
import { formatLanguage } from '@/utils/formatIntlLabel'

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
  const { t, locale } = useI18n()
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

  /** One result per file, in the order given. */
  async function send(files, accepted = {}) {
    const d = await apiPost('/api/subtitles/batch-remove-streams', {
      operations: files.map(({ itemId, fileSize, streams }) => ({
        item_id: itemId,
        file_size: fileSize,
        streams: streams.map(shownStream),
      })),
      ...accepted,
    })
    return d?.results || []
  }

  /**
   * Some files were left as they are for one thing alone: the other tracks would say « French »
   * where they say « French (France) ». Asked once for all of them, they then go on. The answers
   * keep the order of the files, which is how a screen tells whose they are.
   */
  async function askForRegions(files, results) {
    const held = results.filter(r => r.error === REGION_LOST)
    if (!held.length) return results
    const tags = [...new Set(held.flatMap(r => r.regions))]
    const accepted = await mkConfirm({
      title: t('subtitles.regionLostTitle'),
      message: t(
        'subtitles.regionLostMessage',
        {
          count: held.length,
          languages: tags.map(tag => formatLanguage(tag, locale.value)).join(', '),
        },
        held.length,
      ),
      variant: 'warn',
      confirmLabel: t('subtitles.regionLostConfirm'),
    })
    const again = new Map()
    if (accepted) {
      showToast(t('subtitles.removingStream'), TOAST_TYPE.INFO)
      const ids = new Set(held.map(r => r.item_id))
      const theirs = files.filter(file => ids.has(file.itemId))
      for (const r of await send(theirs, { accept_region_loss: true })) again.set(r.item_id, r)
    }
    // Refused, a file is left as it is, as asked: neither done nor failed.
    return results.map(r =>
      r.error === REGION_LOST ? (again.get(r.item_id) ?? { item_id: r.item_id }) : r,
    )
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
      results = await send(files)
      results = await askForRegions(files, results)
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

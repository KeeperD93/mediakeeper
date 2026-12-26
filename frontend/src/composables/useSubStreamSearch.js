import { ref, computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useApi } from '@/composables/useApi'
import { useToast } from '@/composables/useToast'
import { TOAST_TYPE } from '@/constants/toast'
import { useStreamRemoval } from '@/composables/useStreamRemoval'
import { useRunningTotal } from '@/composables/useRunningTotal'

/**
 * Library-side stream search: find existing audio/subtitle tracks
 * across the user's Emby library, select a batch and remove them.
 * Lives here because it inflates SubSearchTab past the 300-line
 * threshold and has no overlap with the OpenSubtitles flow.
 */
export function useSubStreamSearch() {
  const { t } = useI18n()
  const { apiGet } = useApi()
  const { showToast } = useToast()
  const { removing, backups, streamLabel, removeStreams } = useStreamRemoval()

  const streamQuery = ref('')
  const streamTypeFilter = ref('all')
  const streamResults = ref([])
  const {
    total: streamTotal,
    atLeast: streamTotalAtLeast,
    follow: followTotal,
    stop: stopFollowing,
  } = useRunningTotal()
  const streamSearching = ref(false)
  const streamSearched = ref(false)
  const selectedStreams = ref([])
  let _streamOffset = 0

  function searchUrl(start, limit) {
    const params = new URLSearchParams({
      query: streamQuery.value.trim(),
      stream_type: streamTypeFilter.value,
      start: String(start),
      limit: String(limit),
    })
    return `/api/subtitles/search-streams?${params}`
  }

  async function doStreamSearch() {
    if (!streamQuery.value.trim()) return
    stopFollowing()
    streamSearching.value = true
    streamResults.value = []
    streamTotal.value = 0
    selectedStreams.value = []
    backups.value = []
    _streamOffset = 0
    streamSearched.value = true
    try {
      const countUrl = searchUrl(0, 0)
      const d = await apiGet(searchUrl(0, 50))
      if (d) {
        streamResults.value = d.items || []
        followTotal(d, countUrl)
        _streamOffset = streamResults.value.length
      }
    } catch {
      showToast(t('common.error'), TOAST_TYPE.ERR)
    }
    streamSearching.value = false
  }

  async function loadMoreStreams() {
    streamSearching.value = true
    try {
      const d = await apiGet(searchUrl(_streamOffset, 50))
      if (d && d.items) {
        streamResults.value.push(...d.items)
        _streamOffset += d.items.length
      }
    } catch {
      /* silent: stream search fetch */
    }
    streamSearching.value = false
  }

  function isStreamSelected(itemId, index) {
    return selectedStreams.value.some(s => s.item_id === itemId && s.stream_index === index)
  }

  function toggleStreamSelect(itemId, index, item, stream) {
    const idx = selectedStreams.value.findIndex(
      s => s.item_id === itemId && s.stream_index === index,
    )
    if (idx >= 0) selectedStreams.value.splice(idx, 1)
    else
      selectedStreams.value.push({ item_id: itemId, stream_index: index, name: item.name, stream })
  }

  // An external subtitle is a file of its own, not a track to take out of one.
  const removable = item => item.matching_streams.filter(s => !s.is_external)
  const removableCount = computed(() =>
    streamResults.value.reduce((sum, item) => sum + removable(item).length, 0),
  )
  const allSelected = computed(
    () => removableCount.value > 0 && selectedStreams.value.length === removableCount.value,
  )

  function toggleSelectAll() {
    selectedStreams.value = allSelected.value
      ? []
      : streamResults.value.flatMap(item =>
          removable(item).map(stream => ({
            item_id: item.item_id,
            stream_index: stream.index,
            name: item.name,
            stream,
          })),
        )
  }

  /**
   * The tracks after a removed one take another number: read the file again to
   * know it, and stop listing what it does not hold there.
   */
  async function renumber(item, removed) {
    const left = item.matching_streams.filter(s => !removed.includes(s))
    if (!left.some(s => !s.is_external)) return left
    const d = await apiGet(`/api/subtitles/existing/${item.item_id}`).catch(() => null)
    const held = [...(d?.streams || []), ...(d?.audio_streams || [])]
    item.file_size = d?.file_size || 0
    return left.flatMap(s => {
      if (s.is_external) return [s]
      const index = s.index - removed.filter(r => r.index < s.index).length
      const track = held.find(h => h.index === index && h.type === s.type)
      return track ? [{ ...s, index, language: track.language, track_title: track.title }] : []
    })
  }

  function removeFrom(files, message) {
    return removeStreams(files, message, async results => {
      for (const [n, { item, streams }] of files.entries()) {
        if (!results[n]?.success) continue
        item.matching_streams = await renumber(item, streams)
        selectedStreams.value = selectedStreams.value.filter(s => s.item_id !== item.item_id)
      }
      streamResults.value = streamResults.value.filter(i => i.matching_streams.length > 0)
    })
  }

  const fileOf = (item, streams) => ({
    item,
    itemId: item.item_id,
    fileSize: item.file_size,
    streams,
  })

  function removeSingleStream(item, stream) {
    const message = t('subtitles.removeStreamConfirm', { stream: streamLabel(stream) })
    return removeFrom([fileOf(item, [stream])], message)
  }

  function batchRemove() {
    const files = streamResults.value
      .map(item =>
        fileOf(
          item,
          removable(item).filter(s => isStreamSelected(item.item_id, s.index)),
        ),
      )
      .filter(({ streams }) => streams.length)
    if (!files.length) return
    const count = files.reduce((sum, { streams }) => sum + streams.length, 0)
    return removeFrom(files, t('subtitles.batchRemoveConfirm', { count }))
  }

  return {
    streamQuery,
    streamTypeFilter,
    streamResults,
    streamTotal,
    streamTotalAtLeast,
    streamSearching,
    streamSearched,
    selectedStreams,
    removing,
    backups,
    allSelected,
    doStreamSearch,
    loadMoreStreams,
    isStreamSelected,
    toggleStreamSelect,
    toggleSelectAll,
    removeSingleStream,
    batchRemove,
  }
}

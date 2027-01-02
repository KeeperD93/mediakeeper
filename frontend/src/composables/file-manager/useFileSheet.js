/** What a file holds, read by the server when somebody asks: its picture, its sounds and its subtitles. */
import { computed, ref, shallowRef } from 'vue'
import { useApi } from '@/composables/useApi'
import {
  mediaManagerErrorMessage,
  mediaManagerFailureMessage,
} from '@/composables/mediaManagerErrors'

/** ``files``: those of the list, to go from one to the next. */
export function useFileSheet(files) {
  const { apiGet } = useApi()
  const told = shallowRef(null)
  const data = ref(null)
  const failure = ref('')
  const isReading = ref(false)
  const rank = computed(() => files.value.findIndex(one => one.path === told.value?.path))

  // A long file can answer after another was asked for.
  let turn = 0
  async function tell(file) {
    const mine = ++turn
    told.value = file
    data.value = null
    failure.value = ''
    isReading.value = true
    try {
      const found = await apiGet(`/api/media/metadata?path=${encodeURIComponent(file.path)}`)
      if (mine !== turn) return
      if (found.error) failure.value = mediaManagerErrorMessage(found.error)
      else data.value = found
    } catch (e) {
      if (mine !== turn) return
      console.error('[useFileSheet.tell]', e)
      failure.value = mediaManagerFailureMessage(e)
    } finally {
      if (mine === turn) isReading.value = false
    }
  }
  const tellBeside = by => {
    const next = files.value[rank.value + by]
    if (rank.value >= 0 && next) tell(next)
  }
  function closeSheet() {
    turn += 1
    told.value = null
  }

  return { told, data, failure, isReading, rank, tell, tellBeside, closeSheet }
}

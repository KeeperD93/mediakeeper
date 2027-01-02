/** Going through the folders to choose one, without leaving the one that is open behind. */
import { computed, ref } from 'vue'
import { useApi } from '@/composables/useApi'
import {
  mediaManagerErrorMessage,
  mediaManagerFailureMessage,
} from '@/composables/mediaManagerErrors'
import { FILE_TYPE } from '@/constants/mediaManager'
import { stepsOf } from './useFolder'
import { simple } from './useLines'

export function useFolderPicker() {
  const { apiGet } = useApi()
  const place = ref(null)
  const path = ref('')
  // Its path on the disk, as the server gave it.
  const here = ref('')
  const folders = ref([])
  const filter = ref('')
  const error = ref('')
  const isReading = ref(false)

  const steps = computed(() => stepsOf(place.value?.label ?? '', path.value))
  const shown = computed(() => {
    const wanted = simple(filter.value.trim())
    return folders.value.filter(one => simple(one.name).includes(wanted))
  })

  let turn = 0
  /** One that cannot be read says why, and leaves the last one that could. */
  async function look(where, to = '') {
    const mine = ++turn
    isReading.value = true
    error.value = ''
    filter.value = ''
    try {
      const query = new URLSearchParams({ path: to })
      const found = await apiGet(`/api/media/folder/${where.key}?${query}`)
      if (mine !== turn) return
      if (found.error) {
        error.value = mediaManagerErrorMessage(found.error)
        return
      }
      place.value = where
      path.value = to
      here.value = found.here
      folders.value = found.items.filter(one => one.type === FILE_TYPE.FOLDER)
    } catch (e) {
      if (mine !== turn) return
      console.error('[useFolderPicker.look]', e)
      error.value = mediaManagerFailureMessage(e)
    } finally {
      if (mine === turn) isReading.value = false
    }
  }

  return { place, path, here, filter, error, isReading, steps, shown, look }
}

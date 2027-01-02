/** The folders of the server, one level at a time, to choose one of them. */
import { computed, ref } from 'vue'
import { useApi } from '@/composables/useApi'
import {
  mediaManagerErrorMessage,
  mediaManagerFailureMessage,
} from '@/composables/mediaManagerErrors'

const ROOT = '/'

export function useServerFolders() {
  const { apiGet } = useApi()
  const path = ref(ROOT)
  const folders = ref([])
  const error = ref('')
  const isReading = ref(false)
  // Where each folder was found: the first ones are not inside one another.
  const foundIn = new Map()
  const above = computed(() => foundIn.get(path.value) ?? ROOT)
  let turn = 0

  async function look(where) {
    const mine = ++turn
    isReading.value = true
    try {
      const found = await apiGet(`/api/media/browse-dirs?path=${encodeURIComponent(where)}`)
      if (mine !== turn) return
      error.value = found.error ? mediaManagerErrorMessage(found.error) : ''
      folders.value = found.dirs
      found.dirs.forEach(one => foundIn.set(one.path, where))
      path.value = where
    } catch (e) {
      if (mine !== turn) return
      console.error('[useServerFolders.look]', e)
      error.value = mediaManagerFailureMessage(e)
    } finally {
      if (mine === turn) isReading.value = false
    }
  }

  return { ROOT, path, above, folders, error, isReading, look }
}

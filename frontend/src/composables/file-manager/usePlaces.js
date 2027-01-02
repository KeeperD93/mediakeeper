/** The places of the media: the folders an administrator chose to manage, in the order of their tabs. */
import { ref } from 'vue'
import { useApi } from '@/composables/useApi'
import { useToast } from '@/composables/useToast'
import {
  mediaManagerErrorMessage,
  mediaManagerFailureMessage,
} from '@/composables/mediaManagerErrors'
import { TOAST_TYPE } from '@/constants/toast'

export function usePlaces() {
  const { apiGet, apiPost, apiPut, apiDelete } = useApi()
  const { showToast } = useToast()
  const places = ref([])
  const arePlacesKnown = ref(false)

  const say = message => message && showToast(message, TOAST_TYPE.ERR)

  async function loadPlaces() {
    try {
      const found = await apiGet('/api/media/categories')
      if (Array.isArray(found)) places.value = found
    } catch (e) {
      console.error('[usePlaces.loadPlaces]', e)
      say(mediaManagerFailureMessage(e))
    } finally {
      arePlacesKnown.value = true
    }
  }

  /** Save a change of the list; what was shown comes back when the server refuses it. */
  async function change(request) {
    const before = places.value
    try {
      const { error, categories } = await request()
      if (categories) places.value = categories
      if (!error) return true
      console.error('[usePlaces.change] refused', error)
      say(mediaManagerErrorMessage(error))
    } catch (e) {
      console.error('[usePlaces.change]', e)
      say(mediaManagerFailureMessage(e))
    }
    places.value = before
    return false
  }

  const addPlace = (label, path) => change(() => apiPost('/api/media/categories', { label, path }))
  const forgetPlace = key => change(() => apiDelete(`/api/media/categories/${key}`))

  /** Put a tab at the rank of another one. */
  function movePlace(key, toIndex) {
    const from = places.value.findIndex(one => one.key === key)
    const to = Math.max(0, Math.min(toIndex, places.value.length - 1))
    if (from < 0 || from === to) return true
    const before = places.value
    const moved = [...before]
    moved.splice(to, 0, ...moved.splice(from, 1))
    const saved = change(async () => {
      places.value = moved
      return apiPut('/api/media/categories/order', { keys: moved.map(one => one.key) })
    })
    return saved.then(ok => {
      if (!ok) places.value = before
      return ok
    })
  }

  return { places, arePlacesKnown, loadPlaces, addPlace, forgetPlace, movePlace }
}

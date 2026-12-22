import { ref } from 'vue'
import { useApi } from '@/composables/useApi'

const XP_EVENTS_URL = '/api/portal/admin/xp-events'

/**
 * The scheduled XP bonuses, and the libraries one can be limited to. Every call throws
 * on failure and leaves the lists as they were: the screen words what went wrong.
 */
export function useXpEvents() {
  const { apiGet, apiPost, apiPut, apiDelete } = useApi()
  const events = ref([])
  const libraries = ref([])

  async function fetchEvents() {
    events.value = (await apiGet(XP_EVENTS_URL)).items
  }

  async function fetchLibraries() {
    libraries.value = (await apiGet(`${XP_EVENTS_URL}/libraries`)).items
  }

  /** Update the bonus `id`, or create one without it. */
  const saveEvent = (id, payload) =>
    id ? apiPut(`${XP_EVENTS_URL}/${id}`, payload) : apiPost(XP_EVENTS_URL, payload)

  const deleteEvent = id => apiDelete(`${XP_EVENTS_URL}/${id}`)

  return { events, libraries, fetchEvents, fetchLibraries, saveEvent, deleteEvent }
}

import { ref } from 'vue'
import { useApi } from '@/composables/useApi'

const POLLS_URL = '/api/portal/polls'
const PAGE_SIZE = 20

/**
 * The polls as the administration runs them: those open, then the history, the last
 * asked first and a page at a time. Every action throws what the server refused it for.
 */
export function useAdminPolls() {
  const { apiGet, apiPost, apiPut, apiDelete } = useApi()
  const open = ref([])
  const past = ref([])
  /** How many accounts each audience holds. */
  const audiences = ref({})
  const loaded = ref(false)
  const loading = ref(false)
  const failed = ref(false)
  const nextCursor = ref(null)
  let latest = 0

  /** The first page again, the history already unrolled left under it when asked to. */
  async function load({ keepOlder = false } = {}) {
    const request = ++latest
    loading.value = true
    try {
      const page = await apiGet(`${POLLS_URL}/admin?limit=${PAGE_SIZE}`)
      if (request !== latest) return
      const oldest = page.items.at(-1)?.id
      const older = keepOlder ? past.value.filter(poll => poll.id < oldest) : []
      open.value = page.open
      past.value = [...page.items, ...older]
      audiences.value = page.audiences
      if (!older.length) nextCursor.value = page.next_cursor
      loaded.value = true
      failed.value = false
    } catch (err) {
      if (request !== latest) return
      console.error('[useAdminPolls.load]', err)
      failed.value = true
    } finally {
      if (request === latest) loading.value = false
    }
  }

  async function loadMore() {
    const request = ++latest
    loading.value = true
    try {
      const cursor = encodeURIComponent(nextCursor.value)
      const page = await apiGet(`${POLLS_URL}/admin?limit=${PAGE_SIZE}&cursor=${cursor}`)
      if (request !== latest) return
      past.value = [...past.value, ...page.items]
      nextCursor.value = page.next_cursor
    } finally {
      if (request === latest) loading.value = false
    }
  }

  async function deletePoll(id) {
    await apiDelete(`${POLLS_URL}/${id}`)
    // Past the first page, nothing else would take it off the screen.
    past.value = past.value.filter(poll => poll.id !== id)
  }

  return {
    open,
    past,
    audiences,
    loaded,
    loading,
    failed,
    nextCursor,
    load,
    loadMore,
    createPoll: poll => apiPost(POLLS_URL, poll),
    correctPoll: (id, poll) => apiPut(`${POLLS_URL}/${id}`, poll),
    closePoll: id => apiPost(`${POLLS_URL}/${id}/close`),
    deletePoll,
    removeText: (id, text) => apiPost(`${POLLS_URL}/${id}/answers/remove`, { text }),
  }
}

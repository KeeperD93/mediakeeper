import { ref } from 'vue'
import { useApi } from '@/composables/useApi'
import { useRequestStatus } from '@/composables/portal/useRequestStatus'
import { REQUEST_SORT } from '@/constants/requests'
import { DEFAULT_PAGE_SIZE } from '@/constants/pagination'

export function usePortalRequests() {
  const { apiGet, apiPost, apiPut, apiDelete, loading, error } = useApi()
  const { markStatus, invalidate } = useRequestStatus()
  const requests = ref([])
  const quota = ref(null)
  const total = ref(0)

  // Admin queue: offset pagination + server-side sort/filter so the toolbar
  // acts on the whole set, not just the loaded page.
  async function fetchAdminRequests({
    status = null,
    page = 1,
    perPage = DEFAULT_PAGE_SIZE,
    sort = REQUEST_SORT.RECENT,
    mediaType = null,
    hideAvailable = false,
  } = {}) {
    const params = new URLSearchParams({ page, per_page: perPage, sort })
    if (status) params.set('status', status)
    if (mediaType) params.set('type', mediaType)
    if (hideAvailable) params.set('hide_available', 'true')
    try {
      const res = await apiGet(`/api/portal/requests/admin?${params}`)
      if (!res) return
      requests.value = res.items || []
      total.value = res.total || 0
    } catch (e) {
      // Never leave the previous filter's rows on screen; the caller reports it.
      requests.value = []
      total.value = 0
      throw e
    }
  }

  async function createRequest(data) {
    return await apiPost('/api/portal/requests', data)
  }

  async function updateRequestStatus(requestId, status, reason = null, { force = false } = {}) {
    const target = requests.value.find(r => r.id === requestId)
    const res = await apiPut(`/api/portal/requests/${requestId}/status`, {
      status,
      reason,
      force,
      // What this page shows: decided otherwise since, the server says so instead of undoing it.
      expected: target?.status ?? null,
    })
    // Patch the batch-status cache so the home / profile grids reflect the
    // new state immediately rather than waiting for the 30 s TTL — fixes
    // the "statut desync accueil ↔ profil" bug.
    if (target?.tmdb_id) {
      markStatus(target, status, { request_id: requestId })
    }
    return res
  }

  async function deleteRequest(requestId) {
    const target = requests.value.find(r => r.id === requestId)
    const res = await apiDelete(`/api/portal/requests/${requestId}`)
    // Drop the row from local state + invalidate the batch-status cache
    // so the user can re-submit a fresh request immediately.
    requests.value = requests.value.filter(r => r.id !== requestId)
    if (target?.tmdb_id) invalidate(target)
    return res
  }

  async function fetchQuota() {
    try {
      quota.value = await apiGet('/api/portal/requests/quota')
    } catch {
      quota.value = null
    }
  }

  return {
    requests,
    quota,
    total,
    fetchAdminRequests,
    createRequest,
    updateRequestStatus,
    deleteRequest,
    fetchQuota,
    loading,
    error,
  }
}

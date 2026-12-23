import { ref } from 'vue'
import { useApi } from '@/composables/useApi'

export function usePortalAdmin() {
  const { apiGet, loading, error } = useApi()
  const stats = ref(null)

  async function fetchStats() {
    stats.value = await apiGet('/api/portal/admin/stats')
  }

  return {
    stats,
    fetchStats,
    loading,
    error,
  }
}

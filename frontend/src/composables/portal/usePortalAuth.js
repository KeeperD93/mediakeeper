import { ref, readonly } from 'vue'
import { isTemporaryFailure } from '@/composables/apiClient'
import { fetchApiResponse, useApi } from '@/composables/useApi'
import { rateLimitCode } from '@/composables/handle429'

const profile = ref(null)
const isPortalAuth = ref(false)
const unreadNewsCount = ref(0)
const ui = ref({ show_requests_tab: true })
// GDPR opt-in state from /auth/me — drives the Privacy tab visibility
// (``enabled``) and the grace-period banner (``pending_deletion_at``).
// Stays null until the first /auth/me call lands.
const gdpr = ref(null)
// When the server last said all of it.
let readAt = 0

const DEFAULT_GDPR = {
  enabled: false,
  deletion_requested_at: null,
  pending_deletion_at: null,
}

export function usePortalAuth() {
  const { apiPut, loading, error } = useApi()

  function setPortalAuth(nextProfile, unreadCount = 0, nextUi = null, nextGdpr = null) {
    profile.value = nextProfile
    isPortalAuth.value = !!nextProfile
    unreadNewsCount.value = unreadCount
    ui.value = { show_requests_tab: true, ...(nextUi || {}) }
    gdpr.value = nextGdpr ? { ...DEFAULT_GDPR, ...nextGdpr } : null
    readAt = Date.now()
  }

  async function portalAuthFetch(url, options = {}) {
    error.value = null
    loading.value = true

    try {
      const res = await fetchApiResponse(url, {
        ...options,
        retryOn401: false,
        redirectOn401: false,
      })
      if (!res) return { ok: false, status: 0, data: null }

      let data = null
      try {
        data = await res.json()
      } catch {
        data = null
      }
      // The shared toast only when the server gave no reason of its own.
      if (res.status === 429) rateLimitCode(res, data)

      return { ok: res.ok, status: res.status, data }
    } catch (e) {
      error.value = e.message
      throw e
    } finally {
      loading.value = false
    }
  }

  // Null when the server could not say: an account already known stays.
  async function checkPortalAuth() {
    try {
      const res = await portalAuthFetch('/api/portal/auth/me')
      if (isTemporaryFailure(res.status)) return null
      if (res.ok && res.data?.profile) {
        setPortalAuth(res.data.profile, res.data.unread_news_count || 0, res.data.ui, res.data.gdpr)
        return true
      }
    } catch {
      return null
    }
    clearPortalAuth()
    return false
  }

  async function refreshAuth() {
    // Re-pull /auth/me so consumers see the updated ``gdpr`` block
    // (after a deletion-request submit / cancel) without forcing a
    // full ``checkPortalAuth`` reset path.
    try {
      const res = await portalAuthFetch('/api/portal/auth/me')
      if (res.ok && res.data?.profile) {
        setPortalAuth(res.data.profile, res.data.unread_news_count || 0, res.data.ui, res.data.gdpr)
        return true
      }
    } catch {
      // Silent — caller falls back to the existing state.
    }
    return false
  }

  /** The same, once what is known of the account is older than `ms`. */
  async function refreshAuthOlderThan(ms) {
    if (Date.now() - readAt > ms) await refreshAuth()
  }

  async function updateProfile(data) {
    const res = await apiPut('/api/portal/profiles/me', data)
    if (res) profile.value = res
    return res
  }

  // The profile alone changed (a save, a photo, a pinned trophy): the rest of
  // /auth/me stays as it is.
  function replaceProfile(nextProfile) {
    profile.value = nextProfile
  }

  function clearPortalAuth() {
    profile.value = null
    isPortalAuth.value = false
    ui.value = { show_requests_tab: true }
    gdpr.value = null
  }

  return {
    profile: readonly(profile),
    ui: readonly(ui),
    gdpr: readonly(gdpr),
    isPortalAuth: readonly(isPortalAuth),
    unreadNewsCount: readonly(unreadNewsCount),
    checkPortalAuth,
    refreshAuth,
    refreshAuthOlderThan,
    updateProfile,
    replaceProfile,
    setPortalAuth,
    clearPortalAuth,
    loading,
    error,
  }
}

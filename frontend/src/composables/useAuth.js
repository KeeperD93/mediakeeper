import { ref, readonly } from 'vue'
import { fetchApiResponse } from '@/composables/useApi'
import { bareStatusCode, extractDetailCode, isTemporaryFailure } from '@/composables/apiClient'
import { parseRetryAfter, rateLimitCode } from '@/composables/handle429'
import { usePortalAuth } from '@/composables/portal/usePortalAuth'
import { PASSWORD_RULE_ERRORS } from '@/constants/auth'
import { STORAGE_KEYS } from '@/constants/storage'

const user = ref(null)
const isAuthenticated = ref(false)
const mustChangePassword = ref(false)
// Moves when a password changed here closes the session of this page and opens another.
const sessionRenewals = ref(0)

/**
 * Authentication composable.
 * Global state shared across all components.
 */
export function useAuth() {
  /**
   * Check the JWT cookie via /api/auth/me. Null when the server could not say.
   */
  async function checkAuth() {
    try {
      const res = await fetchApiResponse('/api/auth/me', { redirectOn401: false })
      if (isTemporaryFailure(res.status)) return null
      if (!res.ok) {
        user.value = null
        isAuthenticated.value = false
        return false
      }
      const data = await res.json()
      user.value = data
      isAuthenticated.value = true
      mustChangePassword.value = !!data.must_change_password
      return true
    } catch {
      return null
    }
  }

  /**
   * Login. Loads no code of its own once the server has accepted: after an update the
   * files this page would ask for are gone, and that must not read as a refusal.
   * `remember`: signed in until 90 days without a visit, an hour otherwise.
   */
  async function login(username, password, remember) {
    const res = await fetchApiResponse('/api/auth/portal-login', {
      method: 'POST',
      body: JSON.stringify({ username, password, remember }),
      retryOn401: false,
      redirectOn401: false,
    })

    let data
    try {
      const text = await res.text()
      data = text ? JSON.parse(text) : {}
    } catch {
      if (res.status === 503) throw new Error('starting')
      throw new Error('unexpected')
    }

    if (res.status === 503) {
      throw new Error(extractDetailCode(data, 'starting'))
    }

    if (res.status === 429) {
      // A refused sign-in keeps its reason and its wait; anything else is the toast.
      const refused = new Error(rateLimitCode(res, data))
      refused.retryAfter = parseRetryAfter(res.headers.get('Retry-After'))
      throw refused
    }

    if (!res.ok) {
      // A server failure is not a wrong password.
      const fallback = res.status >= 500 ? bareStatusCode(res.status, data) : 'invalid_credentials'
      throw new Error(extractDetailCode(data, fallback))
    }

    if (data.scope === 'admin') {
      user.value = data
      isAuthenticated.value = true
      mustChangePassword.value = !!data.must_change_password
    } else {
      user.value = null
      isAuthenticated.value = false
      mustChangePassword.value = false
      usePortalAuth().setPortalAuth(data.profile, data.unread_news_count || 0, data.ui)
    }

    return data
  }

  /**
   * Logout. The server's answer once it has confirmed, null until then: the session may
   * still be open, and nothing changes here, so nobody leaves the device thinking
   * otherwise. `endpoint`: this browser's notifications, to stop along with the session.
   */
  async function logout(endpoint = null) {
    let answer
    try {
      const res = await fetchApiResponse('/api/auth/logout', {
        method: 'POST',
        body: JSON.stringify({ endpoint }),
        // Signs out even when the page is closed right after the click.
        keepalive: true,
        retryOn401: false,
        redirectOn401: false,
      })
      // A proxy page sent in the server's place is not JSON, and confirms nothing.
      answer = await res.json()
      if (!answer.success) throw new Error(extractDetailCode(answer, `http_${res.status}`))
    } catch (e) {
      console.error('[useAuth.logout]', e)
      return null
    }
    try {
      sessionStorage.setItem(STORAGE_KEYS.JUST_LOGGED_OUT, '1')
    } catch {
      /* ignore */
    }
    user.value = null
    isAuthenticated.value = false
    // Also wipe the in-memory Portal state — the backend logout
    // already clears rq_token server-side, but the composable keeps
    // a module-scoped ref that survives page transitions.
    usePortalAuth().clearPortalAuth()
    return answer
  }

  /**
   * Change password
   */
  async function changePassword(currentPassword, newPassword) {
    const body = JSON.stringify({
      current_password: currentPassword,
      new_password: newPassword,
      confirm_password: newPassword,
    })
    const res = await fetchApiResponse('/api/auth/change-password', {
      method: 'POST',
      body,
      redirectOn401: false,
    })

    // A proxy page is not JSON: as an error it reads as its bare status, and
    // as a "success" it proves nothing, so it is not one.
    const data = await res.json().catch(() => null)
    if (res.status === 429) throw new Error(rateLimitCode(res, data))
    if (!res.ok) {
      // A refused input comes as a list, where a broken password rule gives its name.
      const rule = data?.detail?.find?.(entry => PASSWORD_RULE_ERRORS.includes(entry?.type))
      throw new Error(rule?.type ?? extractDetailCode(data, bareStatusCode(res.status, data)))
    }
    if (!data) throw new Error('unexpected')

    mustChangePassword.value = false
    sessionRenewals.value++
    return data
  }

  return {
    user: readonly(user),
    isAuthenticated: readonly(isAuthenticated),
    mustChangePassword: readonly(mustChangePassword),
    sessionRenewals: readonly(sessionRenewals),
    checkAuth,
    login,
    logout,
    changePassword,
  }
}

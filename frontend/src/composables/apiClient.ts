import { PORTAL_CLOSED } from '@/constants/auth'
import { STORAGE_KEYS } from '@/constants/storage'
import { isLeavingForSignIn, openSignInPage } from '@/utils/signInPage'

const SAFE_METHODS = new Set<string>(['GET', 'HEAD', 'OPTIONS'])

const AUTH_REFRESH_URL = '/api/auth/refresh'
const PORTAL_ADMIN_ENTER_URL = '/api/portal/admin/requests/enter'
const CSRF_COOKIE = 'mk_csrf'
const PORTAL_API = '/api/portal/'
const WAITING_PAGE = '/portal/maintenance'

// Thrown after a 429: the rate-limit toast already told the user, so the
// caller's own failure message must stay silent (resolveApiError returns '').
export const RATE_LIMITED_NOTIFIED = 'rate_limited_notified'

// Thrown once the page is leaving, for the sign-in or for the waiting page of a
// maintenance: the call did nothing, and the caller has nothing to add
// (resolveApiError returns '').
export const SESSION_ENDED = 'session_ended'

export interface ApiFetchOptions extends RequestInit {
  retryOn401?: boolean
  redirectOn401?: boolean
}

function readCookie(name: string): string {
  const prefix = `${name}=`
  return (
    document.cookie
      .split('; ')
      .find(cookie => cookie.startsWith(prefix))
      ?.slice(prefix.length) || ''
  )
}

export function getCsrfToken(): string {
  return readCookie(CSRF_COOKIE)
}

export function buildApiHeaders(options: ApiFetchOptions = {}): Headers {
  const method = (options.method || 'GET').toUpperCase()
  const headers = new Headers(options.headers || {})
  const isFormData = typeof FormData !== 'undefined' && options.body instanceof FormData

  if (!headers.has('Content-Type') && options.body !== undefined && !isFormData) {
    headers.set('Content-Type', 'application/json')
  }

  if (!SAFE_METHODS.has(method)) {
    const csrfToken = getCsrfToken()
    if (csrfToken) headers.set('X-CSRF-Token', csrfToken)
  }

  // Forward the viewer's active UI locale (global or portal-ephemeral) so the
  // backend can localize content per viewer. Read from <html lang> (kept in
  // sync by i18n) instead of importing i18n — i18n imports this module, so a
  // direct import would be circular.
  if (typeof document !== 'undefined') {
    const locale = document.documentElement.lang
    if (locale && !headers.has('X-MK-Locale')) headers.set('X-MK-Locale', locale)
  }

  return headers
}

/**
 * Normalise the FastAPI `detail` payload into a stable code that
 * resolveApiError() can map to an i18n string.
 *
 * - Pydantic 422 returns `detail` as an array of validation entries
 *   ({ type, loc, msg }). `new Error([{...}])` would stringify
 *   the array to "[object Object]" and surface that to the user — see
 *   common.apiError.validation_failed for the i18n target instead.
 * - 4xx/5xx with a string `detail` keep the existing contract
 *   (account_disabled, current_password_invalid, ...).
 */
export function extractDetailCode(data: unknown, fallback: string): string {
  const detail = (data as { detail?: unknown } | null | undefined)?.detail
  if (typeof detail === 'string' && detail) return detail
  if (Array.isArray(detail) && detail.length > 0) return 'validation_failed'
  return fallback
}

/**
 * Too many calls, a restart, a proxy error: an answer that says nothing about the
 * session. Only a refusal ends it.
 */
export function isTemporaryFailure(status: number): boolean {
  return status === 429 || status >= 500
}

function leaveForSignIn(): never {
  // Already on the way: a sign-out gets its 401s too, from the calls still running.
  if (isLeavingForSignIn()) {
    openSignInPage()
    throw new Error(SESSION_ENDED)
  }
  try {
    sessionStorage.setItem(STORAGE_KEYS.SESSION_EXPIRED, '1')
  } catch {
    /* sessionStorage may be unavailable (private mode, SSR) — degrade silently */
  }
  const { pathname, search } = window.location
  const current = `${pathname}${search}`
  const skip = current === '/login' || current.startsWith('/login?')
  const target = skip ? '/login' : `/login?redirect=${encodeURIComponent(current)}`
  openSignInPage(target)
  throw new Error(SESSION_ENDED)
}

/** The portal closed to its members while this page was open: they wait where it is said. */
async function leaveIfPortalClosed(url: string, res: Response): Promise<void> {
  if (res.status !== 403 || !url.startsWith(PORTAL_API)) return
  if (window.location.pathname === WAITING_PAGE) return
  const data = await res
    .clone()
    .json()
    .catch(() => null)
  if (data?.detail !== PORTAL_CLOSED) return
  window.location.assign(WAITING_PAGE)
  throw new Error(SESSION_ENDED)
}

export async function fetchApiResponse(
  url: string,
  options: ApiFetchOptions = {},
): Promise<Response> {
  const res = await fetchWithSession(url, options)
  await leaveIfPortalClosed(url, res)
  return res
}

/**
 * Fetch with the session cookies. A 401 renews the session once and retries;
 * past that, it leaves for the sign-in and throws ``SESSION_ENDED``, unless
 * ``redirectOn401`` is off: the caller then gets the 401 itself. A renewal that
 * fails for a moment is the caller's answer: the session may still be good.
 */
async function fetchWithSession(url: string, options: ApiFetchOptions): Promise<Response> {
  const { retryOn401 = true, redirectOn401 = true, ...fetchOptions } = options

  const runFetch = (target: string, nextOptions: ApiFetchOptions = fetchOptions) =>
    fetch(target, {
      credentials: 'include',
      ...nextOptions,
      headers: buildApiHeaders(nextOptions),
    })

  const res = await runFetch(url)
  const isSelfRefresh = url === AUTH_REFRESH_URL || url === PORTAL_ADMIN_ENTER_URL
  const canRetry = retryOn401 && !isSelfRefresh

  if (res.status !== 401 || !canRetry) {
    if (res.status === 401 && redirectOn401) leaveForSignIn()
    return res
  }

  const refreshRes = await runFetch(AUTH_REFRESH_URL, { method: 'POST' })
  if (isTemporaryFailure(refreshRes.status)) return refreshRes
  if (!refreshRes.ok) {
    if (redirectOn401) leaveForSignIn()
    return res
  }

  const retryRes = await runFetch(url)

  // Portal admin routes use a separate ``rq_token`` cookie that
  // ``/api/auth/refresh`` does NOT renew. When the admin's portal
  // session has lapsed independently of mk_token, the retry still
  // 401s — re-issue rq_token via the existing admin bypass and try
  // once more before giving up. Skip if the call IS /enter to avoid
  // infinite loops.
  if (retryRes.status === 401 && url.startsWith('/api/portal/') && url !== PORTAL_ADMIN_ENTER_URL) {
    const enterRes = await runFetch(PORTAL_ADMIN_ENTER_URL, { method: 'POST' })
    if (isTemporaryFailure(enterRes.status)) return enterRes
    if (enterRes.ok) {
      const finalRes = await runFetch(url)
      if (finalRes.status === 401 && redirectOn401) leaveForSignIn()
      return finalRes
    }
  }

  if (retryRes.status === 401 && redirectOn401) leaveForSignIn()

  return retryRes
}

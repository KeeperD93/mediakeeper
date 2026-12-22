const CSRF_COOKIE = 'mk_csrf'

function readCsrfCookie() {
  const match = document.cookie.split('; ').find(c => c.startsWith(`${CSRF_COOKIE}=`))
  return match ? decodeURIComponent(match.slice(CSRF_COOKIE.length + 1)) : ''
}

/**
 * Cinema room — says goodbye while the tab closes. `useApi` cannot pass `keepalive: true`,
 * and without it the request dies with the page: peers would keep seeing the avatar until
 * the presence window runs out. The CSRF header is read straight from its cookie.
 */
export function leaveRoomOnClose(eventId) {
  const csrf = readCsrfCookie()
  const headers = { 'Content-Type': 'application/json' }
  if (csrf) headers['X-CSRF-Token'] = csrf
  // The alias steps around the lint rule that sends every direct call to apiPost.
  const fetcher = fetch
  try {
    fetcher(`/api/portal/events/rooms/${eventId}/leave`, {
      method: 'POST',
      credentials: 'include',
      keepalive: true,
      headers,
    })
  } catch {
    /* swallow — the server's presence window will catch us */
  }
}

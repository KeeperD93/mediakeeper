import { getCsrfToken } from '@/composables/apiClient'
import { isLeavingForSignIn } from '@/utils/signInPage'

/**
 * Back can bring a page back as it was, straight from the browser's memory, typed text
 * and scroll included. It stays so for the session that left it; for another account,
 * or none, it loads again. The server gives a new CSRF token at each sign-in and takes
 * it away at each sign-out: the same token means the same session.
 */
export function guardRestoredPage(): void {
  let token = ''
  window.addEventListener('pagehide', () => {
    token = getCsrfToken()
    // Nothing to see on the way back until the page knows who is there.
    document.documentElement.style.opacity = '0'
  })
  window.addEventListener('pageshow', event => {
    if (!event.persisted) return
    if (token && token === getCsrfToken() && !isLeavingForSignIn()) {
      document.documentElement.style.opacity = ''
    } else window.location.reload()
  })
}

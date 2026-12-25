import { ref } from 'vue'
import { NavigationFailureType, isNavigationFailure, useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { isTemporaryFailure } from '@/composables/apiClient'
import { useAuth } from '@/composables/useAuth'
import { fetchApiResponse } from '@/composables/useApi'
import { serverAnswers } from '@/composables/serverAnswers'
import { usePortalAuth } from '@/composables/portal/usePortalAuth'
import { STORAGE_KEYS } from '@/constants/storage'
import { isLeavingForSignIn, openSignInPage } from '@/utils/signInPage'

// Long enough not to feed the rate limit that may have refused the check.
const RESUME_RETRY_MS = 15_000

/**
 * Login-page startup flow: wait for the backend to answer, then resolve an
 * already-valid session. An authenticated admin/portal visitor is redirected
 * straight to their destination; everyone else stays on the form with the
 * saved username pre-filled and the logged-out / session-expired banners
 * surfaced. After a sign-in, it leaves for the same destinations. Owns only the
 * startup-flow state — the form inputs stay in the component, which passes the
 * refs this flow writes into.
 */
export function useLoginRedirect({ username, errorMsg, loggedOutMsg, submitting }) {
  const route = useRoute()
  const router = useRouter()
  const { t } = useI18n()
  const { checkAuth, mustChangePassword } = useAuth()

  const backendReady = ref(false)
  const appVersion = ref('')
  let loggedOutTimer = null
  let resumeTimer = null
  let left = false

  function getRedirectTarget() {
    return typeof route.query.redirect === 'string' ? route.query.redirect : ''
  }

  // Where a signed-in visitor goes: a member to the portal, an admin back where the
  // sign-in was asked for.
  function destination(isMember, redirect = getRedirectTarget()) {
    if (isMember) return redirect.startsWith('/portal') ? redirect : '/portal'
    return redirect || '/'
  }

  // A temporary password is changed on the dashboard first.
  function targetAfterSignIn(data) {
    if (data.scope === 'portal') return destination(true)
    if (data.must_change_password) return '/?force_change_password=1'
    return destination(false)
  }

  // The redirect comes from the address bar: a full load never leaves this site, and
  // one too broken to read goes to the home page rather than nowhere.
  function loadInFull(target) {
    let href = '/'
    try {
      const url = new URL(router.resolve(target).href, window.location.origin)
      if (url.origin === window.location.origin) href = url.href
    } catch (err) {
      console.error('[useLoginRedirect.loadInFull]', err)
    }
    window.location.assign(href)
  }

  /**
   * Leaves for where a sign-in leads. `submitting` stays true while the page is
   * left: a press during that navigation would sign in a second time. Only a
   * navigation that ends back here, or throws, frees it.
   */
  async function leaveAfterSignIn(data) {
    const target = targetAfterSignIn(data)
    const stopWatching = () => {
      stopOnEnd()
      stopOnError()
    }
    const stopOnEnd = router.afterEach((to, from, failure) => {
      // Cancelled: a newer navigation took over, and its own end decides.
      if (isNavigationFailure(failure, NavigationFailureType.cancelled)) return
      stopWatching()
      if (router.currentRoute.value.name === 'login') submitting.value = false
    })
    // A navigation that throws never reaches the hook above, and the page stays.
    const stopOnError = router.onError(() => {
      stopWatching()
      submitting.value = false
    })
    try {
      await router.push(target)
    } catch (err) {
      // Signed in, but the next page could not load here (files replaced by an update):
      // load it from the server, busy again until then (the error hook freed it).
      console.error('[useLoginRedirect.leaveAfterSignIn]', err)
      submitting.value = true
      loadInFull(target)
    }
  }

  async function waitForServer() {
    while (!(await serverAnswers())) await new Promise(r => setTimeout(r, 1500))
  }

  async function fetchVersion() {
    try {
      const res = await fetchApiResponse('/api/changelog/current', {
        retryOn401: false,
        redirectOn401: false,
      })
      if (res.ok) {
        const data = await res.json()
        appVersion.value = data.version || ''
      }
    } catch {
      /* silent: version display is cosmetic */
    }
  }

  // Runs after the network checks: a password manager may have filled the field
  // meanwhile, and overwriting only its name would pair it with the wrong password.
  function prefillSavedUsername() {
    const saved = localStorage.getItem(STORAGE_KEYS.SAVED_USERNAME)
    if (saved && !username.value) username.value = saved
  }

  // Leaves for the page asked for when a session is open. Null when the server could not say.
  async function resumeSession(redirect) {
    const isPortalRedirect = redirect.startsWith('/portal')
    const isPortalAdminRedirect = redirect.startsWith('/admin/portal') || isPortalRedirect

    const admin = await checkAuth()
    if (admin) {
      // A temporary password is changed on the dashboard first: a page that needs
      // the portal would refuse the admin and send them straight back here.
      if (mustChangePassword.value) {
        router.replace('/')
        return true
      }
      if (redirect && isPortalAdminRedirect) {
        // Admin's mk_token survived but rq_token did not — re-issue the
        // portal session before honouring the deep-link so the destination
        // page doesn't immediately bounce back here.
        try {
          const entered = await fetchApiResponse('/api/portal/admin/requests/enter', {
            method: 'POST',
            retryOn401: false,
            redirectOn401: false,
          })
          if (isTemporaryFailure(entered.status)) return null
          if (!entered.ok) {
            // The portal is not open to them, and would only send them back here.
            router.replace('/')
            return true
          }
        } catch {
          return null
        }
      }
      router.replace(destination(false, redirect))
      return true
    }

    const member = await usePortalAuth().checkPortalAuth()
    if (member) {
      router.replace(destination(true, redirect))
      return true
    }
    return admin === null || member === null ? null : false
  }

  // Asked again behind the form: a good session needs no password because the server
  // was busy for a moment.
  function resumeLater(redirect) {
    resumeTimer = setTimeout(async () => {
      const askAgain = submitting.value || (await resumeSession(redirect)) === null
      if (askAgain && !left) resumeLater(redirect)
    }, RESUME_RETRY_MS)
  }

  async function resolveSession() {
    const justLoggedOut =
      route.query.logged_out === '1' || sessionStorage.getItem(STORAGE_KEYS.JUST_LOGGED_OUT) === '1'
    const sessionExpired = sessionStorage.getItem(STORAGE_KEYS.SESSION_EXPIRED) === '1'
    // Read once: a sign-in can move the page on while the checks below wait.
    const redirect = getRedirectTarget()

    if (justLoggedOut) {
      try {
        sessionStorage.removeItem(STORAGE_KEYS.JUST_LOGGED_OUT)
        sessionStorage.removeItem(STORAGE_KEYS.SESSION_EXPIRED)
      } catch {
        /* ignore */
      }
      loggedOutMsg.value = t('login.justLoggedOut')
      loggedOutTimer = setTimeout(() => {
        loggedOutMsg.value = ''
        loggedOutTimer = null
      }, 4000)
      fetchVersion()
      prefillSavedUsername()
      return
    }

    if (sessionExpired) {
      try {
        sessionStorage.removeItem(STORAGE_KEYS.SESSION_EXPIRED)
      } catch {
        /* ignore */
      }
    }

    const resumed = await resumeSession(redirect)
    if (resumed) return
    // Not before: a page the portal refuses to an admin leaves for here with a good session.
    // A sign-in typed meanwhile has its own message.
    if (sessionExpired && !submitting.value) errorMsg.value ||= t('login.sessionExpired')
    if (resumed === null) resumeLater(redirect)
    fetchVersion()
    prefillSavedUsername()
  }

  async function start() {
    await waitForServer()
    // Opened inside the app while the server was down: it can now give the fresh page.
    if (isLeavingForSignIn()) {
      openSignInPage()
      return
    }
    backendReady.value = true
    await resolveSession()
  }

  function dispose() {
    left = true
    clearTimeout(resumeTimer)
    if (loggedOutTimer) {
      clearTimeout(loggedOutTimer)
      loggedOutTimer = null
    }
  }

  return { backendReady, appVersion, getRedirectTarget, leaveAfterSignIn, start, dispose }
}

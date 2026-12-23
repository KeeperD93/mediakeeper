import { createRouter, createWebHistory } from 'vue-router'
import { useAuth } from '@/composables/useAuth'
import { isTemporaryFailure } from '@/composables/apiClient'
import { fetchApiResponse } from '@/composables/useApi'
import { usePortalAuth } from '@/composables/portal/usePortalAuth'
import { prefersReducedMotion } from '@/composables/usePrefersReducedMotion'
import { serverAnswers } from '@/composables/serverAnswers'
import {
  chooseSignInPage,
  isLeavingForSignIn,
  openSignInPage,
  stayOnPage,
} from '@/utils/signInPage'
import { adminRoutes } from './routes/admin'
import { portalRoutes } from './routes/portal'

export const loadSignInPage = () => import('@/views/LoginView.vue')

const routes = [
  {
    path: '/login',
    name: 'login',
    component: loadSignInPage,
    meta: { public: true, titleKey: 'login.title' },
  },
  {
    path: '/',
    component: () => import('@/components/layout/AppLayout.vue'),
    children: adminRoutes,
  },
  {
    path: '/portal/login',
    redirect: to => ({
      name: 'login',
      query: {
        redirect: typeof to.query.redirect === 'string' ? to.query.redirect : '/portal',
      },
    }),
  },
  {
    // Portal root.
    path: '/portal',
    component: () => import('@/components/portal/PortalLayout.vue'),
    meta: { requiresPortalAuth: true },
    children: portalRoutes,
  },
  {
    path: '/:pathMatch(.*)*',
    name: 'not-found',
    component: () => import('@/views/NotFoundView.vue'),
    meta: { public: true, titleKey: 'errors.notFoundTitle' },
  },
]

// Dev-only visual matrix for the PosterCard component. Gated behind
// import.meta.env.DEV so the route never reaches a production bundle
// (Vite strips both the import and the entry under `npm run build`).
// Inserted before the catch-all, otherwise the wildcard would swallow it.
if (import.meta.env.DEV) {
  const catchAllIdx = routes.findIndex(r => r.name === 'not-found')
  const devRoute = {
    path: '/portal/_dev/posters',
    name: 'portal-dev-posters',
    component: () => import('@/views/portal/PosterCardPreview.vue'),
    meta: { public: true },
  }
  if (catchAllIdx >= 0) routes.splice(catchAllIdx, 0, devRoute)
  else routes.push(devRoute)
}

const router = createRouter({
  history: createWebHistory(),
  routes,
  scrollBehavior(to, _from, savedPosition) {
    if (savedPosition) return savedPosition
    if (to.hash) {
      // Some pages (PortalSettings tabs) use ``#identity`` / ``#appearance``
      // / ... as state markers — they don't map to a DOM anchor. Skip the
      // scroll silently when nothing matches so Vue Router doesn't log a
      // "couldn't find element" warning on every tab switch.
      if (typeof document !== 'undefined' && document.querySelector(to.hash)) {
        return { el: to.hash, behavior: prefersReducedMotion() ? 'auto' : 'smooth' }
      }
      return false
    }
    return { top: 0, behavior: 'instant' }
  },
})

// Past this wait, the server counts as down.
const SERVER_ANSWER_MS = 5000

// Any way out to the sign-in page (sign-out, expired session, restarted server) loads it
// in full, so that nothing of the account stays (utils/signInPage). A sign-out chooses
// the address; anything else keeps the one already on its way.
// A server that is down has no page to give: the sign-in page then opens inside the app,
// where it waits for the server, and loads in full once it is back (useLoginRedirect).
router.beforeEach(async (to, from) => {
  const leaving = isLeavingForSignIn()
  const signIn = to.name === 'login' && from.matched.length > 0 && from.name !== 'login'
  if (!leaving && !signIn) return true
  // Without its hash: going back to an address that has one would load nothing.
  if (signIn && (!leaving || to.query.logged_out)) chooseSignInPage(to.fullPath.split('#')[0])
  if (!(await serverAnswers(AbortSignal.timeout(SERVER_ANSWER_MS)))) return signIn
  openSignInPage()
  return new Promise(() => {}) // Never settles: this page is going away.
})

// The server is down and this browser never loaded the sign-in page: nothing to show.
router.onError((_error, to) => {
  if (to.name === 'login') stayOnPage()
})

// Auth guard
// - Portal routes accept either an rq_token session or, for a logged-in
//   backoffice admin, an auto-provisioned Portal session.
// - MediaKeeper routes still require the regular mk_token session.
// - When ``maintenance.enabled`` is on, every non-admin portal navigation
//   is redirected to /portal/maintenance. Admins keep full access.
router.beforeEach(async to => {
  // Portal maintenance gate — runs before auth so anonymous visitors
  // land on the holding page instead of the login screen. The target
  // page itself (``portal-maintenance``) is whitelisted to avoid loops.
  if (to.meta.portal && to.name !== 'portal-maintenance') {
    const { useMaintenance } = await import('@/composables/portal/useMaintenance')
    const { fetchMaintenanceState } = useMaintenance()
    const state = await fetchMaintenanceState()
    if (state?.enabled) {
      const portalAuth = usePortalAuth()
      if (!portalAuth.isPortalAuth.value) {
        await portalAuth.checkPortalAuth()
      }
      const role = portalAuth.profile.value?.role
      if (role !== 'admin') {
        // An admin with a temporary password has no portal session yet: the admin
        // shell asks for the change, as outside maintenance.
        const { checkAuth, isAuthenticated, mustChangePassword } = useAuth()
        const pendingAdmin =
          !portalAuth.isPortalAuth.value &&
          (isAuthenticated.value || (await checkAuth())) &&
          mustChangePassword.value
        return pendingAdmin ? { path: '/' } : { name: 'portal-maintenance' }
      }
    }
  }

  // Fully public (login pages, etc.) — let them through.
  if (to.meta.public) return true

  // --- Portal branch ---------------------------------------------------
  if (to.meta.requiresPortalAuth) {
    const portalAuth = usePortalAuth()
    const { isPortalAuth, checkPortalAuth } = portalAuth
    if (isPortalAuth.value) return true
    let ok = await checkPortalAuth()
    if (ok) return true

    const { checkAuth, isAuthenticated, mustChangePassword } = useAuth()
    const isAdmin = isAuthenticated.value || (await checkAuth())
    // A temporary password is changed in the admin shell first: sent to the
    // sign-in, the admin would come straight back here, in a loop.
    if (isAdmin && mustChangePassword.value) return { path: '/' }
    if (isAdmin) {
      try {
        const res = await fetchApiResponse('/api/portal/admin/requests/enter', {
          method: 'POST',
          redirectOn401: false,
        })
        if (res.ok) {
          ok = await portalAuth.checkPortalAuth()
          if (ok) return true
        } else if (!isTemporaryFailure(res.status)) {
          // The portal is not open to them, the administration is.
          return { path: '/' }
        }
      } catch {
        // Fall through to the shared login page.
      }
    }

    return { name: 'login', query: { redirect: to.fullPath } }
  }

  // --- MediaKeeper branch ----------------------------------------------
  const { checkAuth, isAuthenticated } = useAuth()
  if (isAuthenticated.value) return true
  const ok = await checkAuth()
  if (!ok) return { name: 'login', query: { redirect: to.fullPath } }
  return true
})

// Admin shell renders ~10% smaller on desktop: main.css drives
// `html.mk-admin-section { zoom }`. Toggle the marker on every navigation,
// keyed on the AppLayout root ('/'), so the portal and neutral routes
// (login, not-found, dev posters) stay at 100%. Idempotent `toggle` keeps
// it correct across keep-alive and the out-in route transition. This runs
// on the initial navigation too — before the admin content first renders —
// so no pre-paint seed (blocked anyway by the CSP `script-src 'self'`) is
// needed.
router.afterEach(to => {
  const inAdmin = to.matched[0]?.path === '/'
  document.documentElement.classList.toggle('mk-admin-section', inAdmin)
})

export default router

import { createApp } from 'vue'

import App from './App.vue'
import router, { loadSignInPage } from './router'
import i18n, { initializeLocale } from './i18n'
import { setToastRouter } from './composables/useToast'
import { listenForAppInstall } from './composables/portal/useAppInstall'
import { guardRestoredPage } from './utils/restoredPage'
import './styles/main.css'
import './assets/mediamanager.css'

// The browser's install offer can come before the app is mounted: listen from the start.
listenForAppInstall()
guardRestoredPage()

// Once the page asked for has had the network to itself.
const SIGN_IN_PRELOAD_MS = 5000

async function bootstrap() {
  await initializeLocale()

  const app = createApp(App)

  // Global safety net: any error a component does not handle itself must still
  // be logged, never silently swallowed (network failures used to vanish with
  // no console trace). Per-surface handlers still show the user-facing toast.
  app.config.errorHandler = (err, _instance, info) => {
    console.error(`[app.errorHandler] ${info}`, err)
  }
  window.addEventListener('unhandledrejection', event => {
    console.error('[app.unhandledRejection]', event.reason)
  })

  app.use(router)
  setToastRouter(router)
  app.use(i18n)

  app.mount('#app')

  // Offline or during a restart, the app waits on its sign-in page: fetched ahead, since
  // it no longer can be by then.
  setTimeout(() => loadSignInPage().catch(() => {}), SIGN_IN_PRELOAD_MS)
}

void bootstrap()

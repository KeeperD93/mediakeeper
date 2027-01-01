const CACHE_NAME = 'mk-portal-v4'
const PRECACHE = ['/portal', '/manifest.json']
// A browser opens the app where it was left from the copy it kept of that page, however old,
// without asking the server. After an update that copy names files that are gone: a white screen.
const ASK_THE_SERVER = { cache: 'no-cache' }

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) =>
      // addAll is atomic — any single failure aborts the whole install.
      // Use individual puts so a missing precache entry (e.g. /manifest.json
      // during a broken dev build) doesn't break the SW install.
      Promise.all(
        PRECACHE.map((url) =>
          fetch(url, ASK_THE_SERVER).then((res) => (res.ok ? cache.put(url, res) : null)).catch(() => null)
        )
      )
    )
  )
  self.skipWaiting()
})

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k)))
    )
  )
  // Intentionally no self.clients.claim(): claiming the page in flight
  // can intercept subresource fetches before the precache populates,
  // surfacing as a first-load loop on HTTPS deployments. The SW takes
  // over on the next navigation, which is the PWA-recommended default.
})

// Every address of the app gives the same page. The copy shown offline follows the last
// one received: an older one names files that are gone since the update.
function isAppPage(response) {
  const type = response.headers.get('content-type') || ''
  return response.ok && !response.redirected && type.startsWith('text/html')
}

self.addEventListener('fetch', (event) => {
  const { request } = event
  const url = new URL(request.url)

  // Dev mode: never intercept. Vite's HMR, chunk loading, and navigation
  // all break if the SW sits in the middle. We only add value in prod.
  if (url.hostname === 'localhost' || url.hostname === '127.0.0.1') return

  // Only handle same-origin requests — skip cross-origin (TMDB images, etc.)
  if (url.origin !== self.location.origin) return

  // API calls: network only, never cache
  if (url.pathname.startsWith('/api/')) return

  // Navigation: network first, fall back to cached shell, and as a
  // last resort return a plain Response so we never reject respondWith
  // (which is what turned the page blank: respondWith(undefined) → net error).
  if (request.mode === 'navigate') {
    event.respondWith(
      fetch(request, ASK_THE_SERVER)
        .then((response) => {
          if (isAppPage(response)) {
            const copy = response.clone()
            event.waitUntil(
              caches.open(CACHE_NAME).then((cache) => cache.put('/portal', copy)).catch(() => {})
            )
          }
          return response
        })
        .catch(() =>
          caches.match('/portal').then(
            (cached) => cached || new Response('', { status: 504, statusText: 'Offline' })
          )
        )
    )
    return
  }

  // Same-origin assets: cache first, then network
  event.respondWith(
    caches.match(request).then((cached) => {
      if (cached) return cached
      return fetch(request)
        .then((response) => {
          if (response.ok && url.pathname.startsWith('/assets/')) {
            const clone = response.clone()
            caches.open(CACHE_NAME).then((cache) => cache.put(request, clone))
          }
          return response
        })
        .catch(() => new Response('', { status: 504, statusText: 'Offline' }))
    })
  )
})

// Push notifications
self.addEventListener('push', (event) => {
  if (!event.data) return
  const data = event.data.json()
  event.waitUntil(
    self.registration.showNotification(data.title || 'MediaKeeper', {
      body: data.body || '',
      icon: '/assets/icons/mk-icon-192.png',
      // Android draws the badge from its alpha channel only: a white owl shape.
      badge: '/assets/icons/mk-badge-96.png',
      data: data.url ? { url: data.url } : undefined,
    })
  )
})

self.addEventListener('notificationclick', (event) => {
  event.notification.close()
  const raw = event.notification.data?.url
  // Only ever open a same-origin destination — a push payload must not be able
  // to navigate the user to an arbitrary external site.
  let target = '/portal'
  if (raw) {
    try {
      const u = new URL(raw, self.location.origin)
      if (u.origin === self.location.origin) target = u.href
    } catch {
      /* malformed URL -> fall back to the portal home */
    }
  }
  event.waitUntil(clients.openWindow(target))
})

/**
 * What the tests of usePushDevice stand on: a browser with its push box, and what the
 * portal answers about it. The module under test keeps its state at top level, so each
 * test loads it afresh; otherwise one's "already registered" would leak into the next.
 */
import { vi } from 'vitest'

export const KEY =
  'BKw0VvJ7VPC_0VrDhcGD3oGpj1w323Lfawax-WCtrC-iVbOveVX_GiGe4kG40aWonPWNQyPeBhVEBzBj0kCg5bw'
export const BOX = {
  endpoint: 'https://push.example.net/push/abc',
  keys: { p256dh: 'device-public-key', auth: 'device-secret' },
}
export const MARK = 'mark-of-alice'

export const api = { apiFetch: vi.fn(), apiGet: vi.fn(), apiPost: vi.fn(), apiDelete: vi.fn() }

export const box = () => ({
  endpoint: BOX.endpoint,
  toJSON: () => BOX,
  unsubscribe: vi.fn(async () => true),
})

/** `worker: false` for a page the browser serves without one. */
export function browser({ permission = 'granted', subscription = null, worker = true } = {}) {
  const made = box()
  const pushManager = {
    getSubscription: vi.fn(async () => subscription),
    subscribe: vi.fn(async () => made),
  }
  vi.stubGlobal('isSecureContext', true)
  vi.stubGlobal('Notification', {
    permission,
    requestPermission: vi.fn(async () => permission),
  })
  const registration = worker ? { pushManager } : undefined
  vi.stubGlobal('navigator', {
    serviceWorker: {
      getRegistration: async () => registration,
      // Never settles without a worker, as in the browser.
      ready: worker ? Promise.resolve(registration) : new Promise(() => {}),
    },
  })
  return { pushManager, made }
}

/** What the portal says: its key, whose box this is, and who it was taken back from. */
export function portal({
  key = KEY,
  ready = true,
  mark = MARK,
  held = false,
  released = null,
  known = key,
} = {}) {
  const answers = { key: { key, ready, mark }, release: { mark: released, key: known } }
  api.apiFetch.mockImplementation(async url => ({
    json: async () => answers[url.split('/').at(-1).split('?')[0]],
  }))
  api.apiPost.mockImplementation(async url => (url.endsWith('/held') ? { held } : { ok: true }))
}

export async function load() {
  vi.resetModules()
  const module = await import('@/composables/portal/usePushDevice')
  return module.usePushDevice()
}

export function resetBench() {
  vi.clearAllMocks()
  vi.unstubAllGlobals()
  localStorage.clear()
  api.apiGet.mockResolvedValue(null)
  api.apiDelete.mockResolvedValue({ ok: true })
  portal()
}

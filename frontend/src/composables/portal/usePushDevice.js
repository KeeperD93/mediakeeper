/**
 * Notifications on this device: handing its box to the portal, taking it back,
 * asking for a test, and the person's own list of devices.
 *
 * The browser's permission itself lives in `useBrowserNotifications`; what this
 * adds is the portal's side of it. State sits at module scope on purpose: the
 * wizard and the settings tab speak of the one browser the person is using, so
 * they must never hold two answers about it.
 */
import { ref } from 'vue'
import { useBrowserNotifications } from '@/composables/portal/useBrowserNotifications'
import { useApi } from '@/composables/useApi'
import { NOTIFY_STATE } from '@/constants/portalOnboarding'
import { addPausedMark, dropPausedMark, pausedMarks } from '@/utils/portal/pausedPush'

const registered = ref(false)
const devices = ref([])
const busy = ref(false)
// Whether the instance itself can send: its administrator may have turned
// notifications off, and an instance behind no configured address has nothing
// to sign with. `null` until the portal has been asked.
const instanceReady = ref(null)

/** The application server key travels as base64url; subscribe() wants bytes. */
function keyToBytes(raw) {
  const padded = raw.replace(/-/g, '+').replace(/_/g, '/')
  const binary = atob(padded + '='.repeat((4 - (padded.length % 4)) % 4))
  return Uint8Array.from(binary, character => character.charCodeAt(0))
}

/**
 * What the portal subscribes this browser with. Null on a page served without a worker
 * (waiting for one to be `ready` would last forever), and on iPhone and iPad until the
 * portal is added to the home screen.
 */
async function pushManager() {
  const registration = await navigator.serviceWorker?.getRegistration()
  return registration?.pushManager ?? null
}

async function currentSubscription() {
  return (await (await pushManager())?.getSubscription()) ?? null
}

export function usePushDevice() {
  const { apiFetch, apiGet, apiPost, apiDelete } = useApi()
  const { state, request } = useBrowserNotifications()

  // Asked around a sign-in or a sign-out: a refusal must not send to the sign-in page.
  async function ask(path, options) {
    const res = await apiFetch(`/api/portal/push/${path}`, { redirectOn401: false, ...options })
    return res.json()
  }

  /** The public key to subscribe with, the account's mark, and whether a send can work. */
  async function readKey() {
    const answer = await ask('key')
    instanceReady.value = Boolean(answer.ready)
    return answer
  }

  /** Whether a message can leave this instance at all. */
  async function checkInstance() {
    await readKey()
    return instanceReady.value
  }

  /**
   * Whether this browser's box is held for this account. The browser alone cannot say: it
   * keeps the box of whoever signed in before, and one removed from another device.
   */
  async function refresh() {
    const subscription = await currentSubscription()
    const answer =
      subscription && (await apiPost('/api/portal/push/held', { endpoint: subscription.endpoint }))
    registered.value = Boolean(answer?.held)
    return registered.value
  }

  /**
   * Hand this browser's box to the portal, the permission being already given.
   *
   * Split from :func:`enable` so the wizard, which asks for the permission on
   * its own to drive its own step, registers through this very same code rather
   * than a second copy of it.
   */
  async function registerCurrentDevice() {
    busy.value = true
    try {
      const { key, mark } = await readKey()
      const manager = await pushManager()
      if (!key || !manager) return false

      // A worker that was only just installed cannot subscribe yet.
      await navigator.serviceWorker.ready
      const subscription =
        (await manager.getSubscription()) ||
        (await manager.subscribe({
          userVisibleOnly: true,
          applicationServerKey: keyToBytes(key),
        }))

      const box = subscription.toJSON()
      await apiPost('/api/portal/push/subscribe', {
        endpoint: box.endpoint,
        p256dh: box.keys.p256dh,
        auth: box.keys.auth,
      })
      dropPausedMark(mark)
      registered.value = true
      return true
    } finally {
      busy.value = false
    }
  }

  /**
   * Ask the browser, then hand its box over.
   * Returns false when the person said no, or the browser cannot offer it.
   */
  async function enable() {
    if ((await request()) !== NOTIFY_STATE.GRANTED) return false
    return registerCurrentDevice()
  }

  /** Take this browser's box back, on the portal's side and its own. */
  async function disable() {
    busy.value = true
    try {
      const subscription = await currentSubscription()
      if (subscription) {
        try {
          await apiPost('/api/portal/push/unsubscribe', { endpoint: subscription.endpoint })
        } catch {
          // Already gone on the portal's side: the browser still has to let go.
        }
        await subscription.unsubscribe()
      }
      registered.value = false
    } finally {
      busy.value = false
    }
  }

  /**
   * Somebody signs out, their session still open: the portal stops sending here, whoever
   * that was for, and their mark stays for their notifications to start again with them.
   */
  async function pause() {
    const subscription = await currentSubscription()
    if (!subscription) return
    const { mark } = await ask('release', {
      method: 'POST',
      body: JSON.stringify({ endpoint: subscription.endpoint }),
    })
    if (mark) addPausedMark(mark)
    registered.value = false
  }

  /** Signed out: the browser lets go of its box as well, and nothing can reach it. */
  async function letGo() {
    await (await currentSubscription())?.unsubscribe()
  }

  /** Signed in: their notifications start again where a sign-out of theirs stopped them. */
  async function resume() {
    const marks = pausedMarks()
    if (!marks.length || state.value !== NOTIFY_STATE.GRANTED) return
    const { mark } = await readKey()
    if (marks.includes(mark)) await registerCurrentDevice()
  }

  async function loadDevices() {
    const answer = await apiGet('/api/portal/push/devices')
    devices.value = answer?.devices || []
    return devices.value
  }

  /** Forget one device from the list, this browser's included. */
  async function forget(deviceId) {
    busy.value = true
    try {
      await apiDelete(`/api/portal/push/devices/${deviceId}`)
      devices.value = devices.value.filter(device => device.id !== deviceId)
    } finally {
      busy.value = false
    }
  }

  /** Push one message to every device of the account; answers what happened. */
  async function sendTest() {
    busy.value = true
    try {
      return await apiPost('/api/portal/push/test')
    } finally {
      busy.value = false
    }
  }

  return {
    state,
    registered,
    devices,
    busy,
    instanceReady,
    checkInstance,
    refresh,
    enable,
    registerCurrentDevice,
    disable,
    pause,
    letGo,
    resume,
    loadDevices,
    forget,
    sendTest,
  }
}

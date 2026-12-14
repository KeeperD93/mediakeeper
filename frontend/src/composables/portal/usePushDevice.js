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

const registered = ref(false)
const devices = ref([])
const busy = ref(false)

/** The application server key travels as base64url; subscribe() wants bytes. */
function keyToBytes(raw) {
  const padded = raw.replace(/-/g, '+').replace(/_/g, '/')
  const binary = atob(padded + '='.repeat((4 - (padded.length % 4)) % 4))
  return Uint8Array.from(binary, character => character.charCodeAt(0))
}

async function currentSubscription() {
  // Absent on a page the browser serves without a worker, and on iOS until the
  // portal is added to the home screen.
  if (!('serviceWorker' in navigator)) return null
  const registration = await navigator.serviceWorker.ready
  return registration.pushManager.getSubscription()
}

export function usePushDevice() {
  const { apiGet, apiPost, apiDelete } = useApi()
  const { state, request } = useBrowserNotifications()

  /** Whether this browser already handed its box over. */
  async function refresh() {
    registered.value = Boolean(await currentSubscription())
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
      const answer = await apiGet('/api/portal/push/key')
      if (!answer?.key) return false

      const registration = await navigator.serviceWorker.ready
      const subscription =
        (await registration.pushManager.getSubscription()) ||
        (await registration.pushManager.subscribe({
          userVisibleOnly: true,
          applicationServerKey: keyToBytes(answer.key),
        }))

      const box = subscription.toJSON()
      await apiPost('/api/portal/push/subscribe', {
        endpoint: box.endpoint,
        p256dh: box.keys.p256dh,
        auth: box.keys.auth,
      })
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
    refresh,
    enable,
    registerCurrentDevice,
    disable,
    loadDevices,
    forget,
    sendTest,
  }
}

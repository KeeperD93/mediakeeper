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
import { NOTIFY_STATE, PUSH_FAILURE } from '@/constants/portalOnboarding'
import { addPausedMark, dropPausedMark, pausedMarks } from '@/utils/portal/pausedPush'
import {
  answeredInTime,
  currentSubscription,
  isOpenedWith,
  keyToBytes,
  pushManager,
} from '@/utils/portal/pushBox'

const registered = ref(false)
const devices = ref([])
const busy = ref(false)
// Whether this browser is being turned on, and who failed the last time the person asked.
const enabling = ref(false)
const failure = ref(null)
// Whether the instance itself can send: its administrator may have turned
// notifications off, and an instance behind no configured address has nothing
// to sign with. `null` until the portal has been asked.
const instanceReady = ref(null)
// What this browser would remember whoever is signed in by, once the portal has said it.
let ownMark = null
// The registration under way, if any, and who it waits for: the one that failed if it stops.
let registering = null
let waitsFor = PUSH_FAILURE.PORTAL
// The `resume` under way, if any: until it is over, the portal may say that this browser is silent.
let underWay = null

export function usePushDevice() {
  const { apiFetch, apiGet, apiPost, apiDelete } = useApi()
  const { state, request } = useBrowserNotifications()

  /** The public key to subscribe with, the account's mark, and whether a send can work. */
  async function readKey() {
    // Asked at a sign-in too: a refusal must not send back to the sign-in page.
    const res = await apiFetch('/api/portal/push/key', { redirectOn401: false })
    const answer = await res.json()
    instanceReady.value = Boolean(answer.ready)
    ownMark = answer.mark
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
   * Hand this browser's box to the portal, the permission being already given. A browser may
   * take half a minute the first time: asked again meanwhile, it is the same registration,
   * as two at once would open two boxes for one browser.
   */
  function registerCurrentDevice() {
    registering ??= registerAlone().finally(() => {
      registering = null
    })
    return registering
  }

  async function registerAlone() {
    busy.value = true
    enabling.value = true
    waitsFor = PUSH_FAILURE.PORTAL
    try {
      const { key, mark } = await readKey()
      if (!key) throw new Error('no_push_key')
      waitsFor = PUSH_FAILURE.BROWSER
      const box = (await answeredInTime(openBox(key, mark))).toJSON()
      waitsFor = PUSH_FAILURE.PORTAL
      await apiPost('/api/portal/push/subscribe', {
        endpoint: box.endpoint,
        p256dh: box.keys.p256dh,
        auth: box.keys.auth,
      })
      dropPausedMark(mark)
      registered.value = true
    } finally {
      enabling.value = false
      busy.value = false
    }
  }

  /** This browser's box, opened with this key. */
  async function openBox(key, mark) {
    const manager = await pushManager()
    if (!manager) throw new Error('no_worker')
    // A worker that was only just installed cannot subscribe yet.
    await navigator.serviceWorker.ready
    const subscription = await manager.getSubscription()
    if (subscription && isOpenedWith(subscription, key)) return subscription
    if (subscription) {
      // Kept until the new box is held: cut short, this starts again at the next opening.
      addPausedMark(mark)
      await giveUp(subscription)
    }
    return manager.subscribe({ userVisibleOnly: true, applicationServerKey: keyToBytes(key) })
  }

  /**
   * Ask the browser, then hand its box over. Returns false when the person said no, and when
   * the browser or the portal did not follow: `failure` then says which.
   */
  async function enable() {
    failure.value = null
    if ((await request()) !== NOTIFY_STATE.GRANTED) return false
    try {
      await registerCurrentDevice()
      return true
    } catch (err) {
      console.error('[usePushDevice.enable]', err)
      failure.value = waitsFor
      return false
    }
  }

  async function giveUp(subscription) {
    try {
      await apiPost('/api/portal/push/unsubscribe', { endpoint: subscription.endpoint })
    } catch {
      // Already gone on the portal's side: the browser still has to let go.
    }
    // After the answer: one to `refresh`, asked just before, would say it is still held.
    registered.value = false
    await subscription.unsubscribe()
  }

  /** Take this browser's box back, on the portal's side and its own. */
  async function disable() {
    busy.value = true
    try {
      const subscription = await currentSubscription()
      if (subscription) await giveUp(subscription)
      registered.value = false
      // Turned off by hand: a repair cut short earlier must not turn it on again.
      dropPausedMark(ownMark)
    } finally {
      busy.value = false
    }
  }

  /** Where this browser's notifications arrive, for a sign-out to stop them. */
  async function address() {
    return (await currentSubscription())?.endpoint ?? null
  }

  /**
   * Signed out, and the portal sends nothing here any more: the browser lets go as well.
   * The mark of whoever they were for stays, for them to start again with that account.
   */
  async function letGo(mark) {
    if (mark) addPausedMark(mark)
    registered.value = false
    await (await currentSubscription())?.unsubscribe()
  }

  /**
   * Somebody is signed in: what this browser still got for another account stops, and
   * their own notifications start again where they had been stopped, or where the portal
   * changed keys since: a database put back from elsewhere brings others.
   */
  function resume() {
    // What went wrong for whoever was here before is not theirs.
    failure.value = null
    const run = resumeInTurn().finally(() => {
      if (underWay === run) underWay = null
    })
    underWay = run
    return run
  }

  /** The `resume` under way, or null: what is read before its end is to be read again. */
  const resumeUnderWay = () => underWay

  async function resumeInTurn() {
    if (!navigator.locks) return resumeAlone()
    // Tabs opened together would each give up the box another just got: one at a time. The
    // others wait their turn: it may be closed in the middle, or somebody else sign in meanwhile.
    const start = async lock => {
      if (lock) await resumeAlone()
      return Boolean(lock)
    }
    const isDone = await navigator.locks.request('mk-push-resume', { ifAvailable: true }, start)
    if (isDone) return
    await navigator.locks.request('mk-push-resume', async () => {
      await resumeAlone()
      // What this page read meanwhile was about the box the other tab gave up.
      if ((await refresh()) || devices.value.length) await loadDevices()
    })
  }

  async function resumeAlone() {
    const key = await sendAwayTheOneBefore()
    if (state.value !== NOTIFY_STATE.GRANTED) return
    const subscription = await currentSubscription()
    const isDeaf = subscription && !(key && isOpenedWith(subscription, key))
    // Held for nobody, somebody took this browser off their list: it stays off.
    if (!(isDeaf && (await refresh())) && !(await isPausedHere())) return
    try {
      await registerCurrentDevice()
    } finally {
      // A list on screen still shows the box given up, and could no longer take it off.
      if (isDeaf) await loadDevices()
    }
  }

  // Makes no pair: a new one matches none of these marks, and the good one may be back later.
  async function isPausedHere() {
    const marks = pausedMarks()
    if (!marks.length) return false
    const res = await apiFetch('/api/portal/push/key?make=false', { redirectOn401: false })
    return marks.includes((await res.json()).mark)
  }

  // Their session ran out here, nobody signed out: the portal alone knows whose box it is.
  async function sendAwayTheOneBefore() {
    const endpoint = await address()
    if (!endpoint) return
    const res = await apiFetch('/api/portal/push/release', {
      method: 'POST',
      body: JSON.stringify({ endpoint }),
      redirectOn401: false,
    })
    const { mark, key } = await res.json()
    if (mark) await letGo(mark)
    return key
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
    enabling,
    failure,
    instanceReady,
    checkInstance,
    refresh,
    enable,
    disable,
    address,
    letGo,
    resume,
    resumeUnderWay,
    loadDevices,
    forget,
    sendTest,
  }
}

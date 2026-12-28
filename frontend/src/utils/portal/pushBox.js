/** The browser's own side of notifications: its push box, and the key it was opened with. */
import { PUSH_ANSWER_TIMEOUT_MS } from '@/constants/portalOnboarding'

/** The application server key travels as base64url; subscribe() wants bytes. */
export function keyToBytes(raw) {
  const padded = raw.replace(/-/g, '+').replace(/_/g, '/')
  const binary = atob(padded + '='.repeat((4 - (padded.length % 4)) % 4))
  return Uint8Array.from(binary, character => character.charCodeAt(0))
}

/**
 * Whether this box was opened with the key the portal signs with today: a push service refuses
 * any other. A browser that does not say which key it used is taken to be right.
 */
export function isOpenedWith(subscription, key) {
  const used = subscription.options?.applicationServerKey
  if (!used) return true
  const bytes = new Uint8Array(used)
  const wanted = keyToBytes(key)
  return bytes.length === wanted.length && bytes.every((byte, index) => byte === wanted[index])
}

/**
 * What the portal subscribes this browser with. Null on a page served without a worker
 * (waiting for one to be `ready` would last forever), and on iPhone and iPad until the
 * portal is added to the home screen.
 */
export async function pushManager() {
  const registration = await navigator.serviceWorker?.getRegistration()
  return registration?.pushManager ?? null
}

/** A browser that never answers must not keep the person waiting, unable to try again. */
export function answeredInTime(work) {
  let timer
  const late = new Promise((_resolve, reject) => {
    timer = setTimeout(() => reject(new Error('push_timeout')), PUSH_ANSWER_TIMEOUT_MS)
  })
  return Promise.race([work, late]).finally(() => clearTimeout(timer))
}

export async function currentSubscription() {
  return (await (await pushManager())?.getSubscription()) ?? null
}

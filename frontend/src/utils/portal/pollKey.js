import { STORAGE_KEYS } from '@/constants/storage'

const KEY = /^[0-9a-f]{32}$/
const KEY_BYTES = 16
// For a browser that refuses to keep anything: as long as the page lives.
const inMemory = new Map()

const nameOf = userId => `${STORAGE_KEYS.POLL_KEY}_${userId}`

/**
 * The key this browser proves the anonymous answers of an account with. The server keeps
 * it nowhere, nor what it leads to: null when none was drawn here, and another browser
 * has no way to know the answers given with it.
 */
export function pollKey(userId) {
  let kept = null
  try {
    kept = localStorage.getItem(nameOf(userId))
  } catch {
    /* storage refused */
  }
  return KEY.test(kept) ? kept : (inMemory.get(userId) ?? null)
}

/** The same key, drawn the first time: kept before anything is sent, a lost reply loses nothing. */
export function ensurePollKey(userId) {
  const known = pollKey(userId)
  if (known) return known
  // Neither `randomUUID` nor `subtle`: a browser has them over HTTPS only.
  const drawn = crypto.getRandomValues(new Uint8Array(KEY_BYTES))
  const key = Array.from(drawn, byte => byte.toString(16).padStart(2, '0')).join('')
  inMemory.set(userId, key)
  try {
    localStorage.setItem(nameOf(userId), key)
  } catch {
    /* storage refused: the answer goes through all the same */
  }
  return key
}

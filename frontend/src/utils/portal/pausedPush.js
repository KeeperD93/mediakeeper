/**
 * The accounts whose notifications stopped here because somebody signed out, or another
 * account signed in, for them to start again when the same account is back. Each one is a
 * mark the server made: the browser cannot tell from it who that was.
 */
import { STORAGE_KEYS } from '@/constants/storage'

export function pausedMarks() {
  try {
    const marks = JSON.parse(localStorage.getItem(STORAGE_KEYS.PUSH_PAUSED))
    return Array.isArray(marks) ? marks : []
  } catch {
    // Storage blocked, or holding something else: nobody to recognise.
    return []
  }
}

function keep(marks) {
  try {
    if (marks.length) localStorage.setItem(STORAGE_KEYS.PUSH_PAUSED, JSON.stringify(marks))
    else localStorage.removeItem(STORAGE_KEYS.PUSH_PAUSED)
  } catch (err) {
    console.error('[pausedPush.keep]', err)
  }
}

export const addPausedMark = mark => keep([...new Set([...pausedMarks(), mark])])
export const dropPausedMark = mark => keep(pausedMarks().filter(kept => kept !== mark))

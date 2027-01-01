import { useAuth } from '@/composables/useAuth'
import { NEWS_TYPE } from '@/constants/dailyDigest'
import { STORAGE_KEYS } from '@/constants/storage'
import { formOf } from '@/utils/portal/newsForm'

const BLANK = formOf(null)
const TYPES = Object.values(NEWS_TYPE)

/** The fields of a draft, or null when what was kept is not one. */
function fieldsOf(kept) {
  const entries = Object.keys(BLANK).map(name => [name, kept?.fields?.[name]])
  const whole = entries.every(([name, value]) => typeof value === typeof BLANK[name])
  return whole && TYPES.includes(kept.fields.type) ? Object.fromEntries(entries) : null
}

/**
 * The news items an administrator has started and not published: one for a new item, one for
 * each item being edited. Kept by this browser alone, under the account that writes them, as
 * it can serve several people; signing out leaves them, and nobody else is shown them.
 */
export function useNewsDrafts() {
  // Read once: what is still being written when they sign out is theirs too.
  const account = useAuth().user.value?.username
  const nameOf = newsId => `${STORAGE_KEYS.NEWS_DRAFT}:${account}:${newsId ?? 'new'}`

  function read(newsId) {
    if (!account) return null
    try {
      const kept = JSON.parse(localStorage.getItem(nameOf(newsId)))
      const fields = fieldsOf(kept)
      if (!fields || !Number.isFinite(kept.savedAt)) return null
      return { fields, savedAt: kept.savedAt, version: kept.version ?? null }
    } catch {
      // Storage refused, or holding something else: nothing to take up again.
      return null
    }
  }

  /** False when it is not kept: storage full or closed, or nobody known to keep it for. */
  function keep(newsId, draft) {
    if (!account) return false
    try {
      localStorage.setItem(nameOf(newsId), JSON.stringify(draft))
      return true
    } catch {
      return false
    }
  }

  function drop(newsId) {
    try {
      localStorage.removeItem(nameOf(newsId))
    } catch {
      /* storage refused: nothing was kept either */
    }
  }

  return { read, keep, drop }
}

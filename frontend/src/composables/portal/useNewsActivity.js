import { resolveScopedError, useApi } from '@/composables/useApi'
import { useToast } from '@/composables/useToast'
import { NEWS_OPENING_GAP_MS, NEWS_REFUSAL } from '@/constants/newsActivity'
import { TOAST_TYPE } from '@/constants/toast'

const NEWS_URL = '/api/portal/news'

/** What the member does with the news: see one, open it, react to it. */
export function useNewsActivity() {
  const { apiPost, apiPut } = useApi()
  const { showToast } = useToast()

  const shown = new Set()
  const openedAt = new Map()

  // Best effort: a lost count is no reason to bother whoever reads.
  const note = (id, what) => apiPost(`${NEWS_URL}/${id}/${what}`).catch(() => {})

  /** On screen, its text folded or not: once, whatever the view is switched to. */
  function noteShown(id) {
    if (shown.has(id)) return
    shown.add(id)
    note(id, 'seen')
  }

  function noteOpened(id) {
    const now = Date.now()
    if (now - (openedAt.get(id) ?? -Infinity) < NEWS_OPENING_GAP_MS) return
    openedAt.set(id, now)
    note(id, 'opened')
  }

  /**
   * Leave this smiley on a news item, or none. The screen follows the answer, never the click:
   * what it shows is what is kept. `busy` holds the others back meanwhile.
   */
  async function react(item, reaction) {
    if (!item.reactions || item.reactions.busy) return
    item.reactions.busy = true
    try {
      const answer = await apiPut(`${NEWS_URL}/${item.id}/reaction`, { reaction })
      item.reactions = answer.reactions
    } catch (err) {
      console.error('[useNewsActivity.react]', err)
      item.reactions.busy = false
      // The page was open before: it now shows what the next one would.
      if (err.message === NEWS_REFUSAL.REACTIONS_OFF) item.reactions = null
      if (err.message === NEWS_REFUSAL.OVER) item.live = false
      showToast(
        resolveScopedError(
          'portal.news.reactions.refused',
          err.message,
          'portal.news.reactions.failed',
        ),
        TOAST_TYPE.ERR,
      )
    }
  }

  return { noteShown, noteOpened, react }
}

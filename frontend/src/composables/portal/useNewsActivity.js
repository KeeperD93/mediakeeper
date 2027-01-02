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
  /** The reaction each news item should end with, while one of them is on its way. */
  const wanted = new Map()

  // Best effort: a lost count is no reason to bother whoever reads.
  const note = (path, body) => apiPost(`${NEWS_URL}/${path}`, body).catch(() => {})

  /** Their titles are on screen: each is said once, whatever the view is switched to. */
  function noteShown(ids) {
    const fresh = ids.filter(id => !shown.has(id))
    if (!fresh.length) return
    for (const id of fresh) shown.add(id)
    note('seen', { news: fresh })
  }

  function noteOpened(id) {
    const now = Date.now()
    if (now - (openedAt.get(id) ?? -Infinity) < NEWS_OPENING_GAP_MS) return
    openedAt.set(id, now)
    note(`${id}/opened`)
  }

  /**
   * Leave this smiley on a news item, or take back the one on show (null). The screen follows
   * the answer, never the click: what it shows is what is kept. Pressed meanwhile, the last
   * choice leaves next.
   */
  async function react(item, reaction) {
    if (!item.reactions) return
    const isSending = wanted.has(item)
    // Behind another smiley, pressing the one still on show is going back to it.
    wanted.set(item, reaction ?? (wanted.get(item) ? item.reactions.mine : null))
    if (isSending) return
    try {
      let sent
      do {
        sent = wanted.get(item)
        const answer = await apiPut(`${NEWS_URL}/${item.id}/reaction`, { reaction: sent })
        item.reactions = answer.reactions
      } while (wanted.get(item) !== sent)
    } catch (err) {
      console.error('[useNewsActivity.react]', err)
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
    } finally {
      wanted.delete(item)
    }
  }

  return { noteShown, noteOpened, react }
}

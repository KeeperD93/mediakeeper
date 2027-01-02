import { ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useApi } from '@/composables/useApi'
import { useToast } from '@/composables/useToast'
import { useNewsActivity } from '@/composables/portal/useNewsActivity'
import { usePolls } from '@/composables/portal/usePolls'
import { usePortalNews } from '@/composables/portal/usePortalNews'
import { TOAST_TYPE } from '@/constants/toast'

const DIGEST_URL = '/api/portal/daily-digest'
const CHANGELOG_SEEN_URL = '/api/portal/changelog/seen'

/**
 * Data of the daily digest window: the digest, whether it was closed today, the
 * view the account keeps (full or compact), and what the window learns about the
 * news and the new Portal version it shows.
 */
export function useDailyDigest() {
  const { apiGet, apiPost, apiPut } = useApi()
  const { markRead } = usePortalNews()
  const { noteShown, noteOpened, react } = useNewsActivity()
  const { adopt: adoptPolls } = usePolls()
  const { showToast } = useToast()
  const { t } = useI18n()

  const digest = ref(null)
  const dismissed = ref(false)
  const compact = ref(false)
  const loading = ref(false)
  const error = ref(false)
  // News whose whole text the window showed without « Read more »: read on close.
  const seenNews = new Set()
  // Whose digest it is.
  let member = null
  let viewRequest = 0
  let latestLoad = 0

  /** Returns whether its answer is the one shown: read again meanwhile, it makes way for the next. */
  async function load({ force = false } = {}) {
    const request = ++latestLoad
    loading.value = true
    error.value = false
    const viewRequestAtStart = viewRequest
    try {
      const data = await apiGet(force ? `${DIGEST_URL}?force=true` : DIGEST_URL)
      if (request !== latestLoad) return false
      dismissed.value = !!data?.dismissed
      // A switch made while loading wins over the view the answer remembers.
      if (viewRequest === viewRequestAtStart) compact.value = !!data?.compact
      digest.value = data?.digest || null
      member = data?.member
      // They live on their own from here: read again while the window is open, and after an answer.
      adoptPolls(digest.value?.polls ?? [], member)
      seenNews.clear()
      return true
    } catch {
      if (request === latestLoad) error.value = true
      return false
    } finally {
      if (request === latestLoad) loading.value = false
    }
  }

  /** Shown for the day: the window waits for tomorrow before opening by itself. */
  async function dismiss() {
    readSeenNews()
    try {
      // The version it showed is not shown again: a page opened before an update shows none.
      await apiPost(`${DIGEST_URL}/dismiss`, { release: digest.value?.release?.version ?? null })
    } catch {
      /* best effort: the window still closes */
    }
  }

  /** The view switches at once; a refused save puts the previous one back. */
  async function setCompact(value) {
    const previous = compact.value
    const request = ++viewRequest
    compact.value = value
    try {
      await apiPut(`${DIGEST_URL}/view`, { compact: value })
    } catch {
      if (request !== viewRequest) return
      compact.value = previous
      showToast(t('portal.dailyDigest.viewError'), TOAST_TYPE.ERR)
    }
  }

  function findNews(id) {
    return digest.value?.news?.find(item => item.id === id)
  }

  function sendRead(item) {
    item.is_new = false
    // Best effort, like closing for the day: a lost mark only shows « New » again next time.
    markRead(item.id, true).catch(() => {})
  }

  /** The viewer opened the whole text, again or not: the « New » mark goes at once. */
  function readNews(id) {
    noteOpened(member, id)
    const item = findNews(id)
    seenNews.delete(id)
    if (item?.is_new) sendRead(item)
  }

  function noteNewsSeen(id) {
    if (findNews(id)?.is_new) seenNews.add(id)
  }

  function reactToNews(id, reaction) {
    const item = findNews(id)
    if (item) react(member, item, reaction)
  }

  function readSeenNews() {
    for (const id of seenNews) {
      const item = findNews(id)
      if (item?.is_new) sendRead(item)
    }
    seenNews.clear()
  }

  /** The viewer opened the new version's changes: the « New » mark goes at once. */
  function openRelease() {
    const release = digest.value?.release
    if (!release?.is_new) return
    release.is_new = false
    // Best effort too: a lost mark only shows the version as new again next time.
    apiPost(CHANGELOG_SEEN_URL, { version: release.version }).catch(() => {})
  }

  return {
    digest,
    dismissed,
    compact,
    loading,
    error,
    load,
    dismiss,
    setCompact,
    noteNewsShown: ids => noteShown(member, ids),
    readNews,
    noteNewsSeen,
    reactToNews,
    openRelease,
  }
}

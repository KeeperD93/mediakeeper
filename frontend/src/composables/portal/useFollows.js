import { ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { resolveScopedError, useApi } from '@/composables/useApi'
import { useToast } from '@/composables/useToast'
import { MEDIA_TYPE } from '@/constants/media'
import { TOAST_TYPE } from '@/constants/toast'
import { localizedDay } from '@/utils/datetime'

const SCOPE = 'portal.follows'
const COLLECTION_URL = {
  [MEDIA_TYPE.TV]: '/api/portal/follows/series',
  [MEDIA_TYPE.MOVIE]: '/api/portal/follows/releases',
}

/** Follow a series or wait for a film, and stop. */
export function useFollows() {
  const { t } = useI18n()
  const { apiPost, apiDelete } = useApi()
  const { showToast } = useToast()

  function done({ media_type: type, title, release_day: day }, wanted) {
    if (!wanted) return t(`${SCOPE}.${type}.stopped`, { title })
    return day
      ? t(`${SCOPE}.${type}.startedFor`, { title, date: localizedDay(day) })
      : t(`${SCOPE}.${type}.started`, { title })
  }

  /** Whether the title is followed now: what was asked for, unless the server refused. */
  async function setFollowed(media, wanted) {
    const url = `${COLLECTION_URL[media.media_type]}/${media.tmdb_id}`
    let kept
    try {
      kept = await (wanted ? apiPost(url) : apiDelete(url))
    } catch (e) {
      console.error('[useFollows.setFollowed]', e)
      showToast(
        resolveScopedError(`${SCOPE}.errors`, e.message, `${SCOPE}.errors.failed`),
        TOAST_TYPE.ERR,
      )
      return !wanted
    }
    // Kept, but the member turned these notifications off: promising one would be false.
    if (kept.muted) showToast(t(`${SCOPE}.muted`), TOAST_TYPE.WARN)
    else showToast(done(media, wanted), TOAST_TYPE.OK)
    return wanted
  }

  return { setFollowed }
}

/** The titles of one kind the member keeps an eye on, for a screen that lists them. */
export function useFollowedTitles(mediaType) {
  const { t } = useI18n()
  const { apiGet } = useApi()
  const { showToast } = useToast()
  const { setFollowed } = useFollows()
  const items = ref([])
  const loading = ref(true)
  const failed = ref(false)
  // What asks for the next page, null once they are all there.
  const nextCursor = ref(null)
  const loadingMore = ref(false)

  async function load() {
    loading.value = true
    failed.value = false
    try {
      const page = await apiGet(COLLECTION_URL[mediaType])
      items.value = page.items
      nextCursor.value = page.next_cursor
    } catch (e) {
      console.error('[useFollowedTitles.load]', e)
      failed.value = true
    } finally {
      loading.value = false
    }
  }

  async function loadMore() {
    loadingMore.value = true
    try {
      const cursor = encodeURIComponent(nextCursor.value)
      const page = await apiGet(`${COLLECTION_URL[mediaType]}?cursor=${cursor}`)
      // A film put off since the page before comes again: it is shown at its new place only.
      const again = new Set(page.items.map(item => item.tmdb_id))
      items.value = [...items.value.filter(item => !again.has(item.tmdb_id)), ...page.items]
      nextCursor.value = page.next_cursor
    } catch (e) {
      console.error('[useFollowedTitles.loadMore]', e)
      showToast(t(`${SCOPE}.loadFailed`), TOAST_TYPE.ERR)
    } finally {
      loadingMore.value = false
    }
  }

  async function remove(item) {
    if (await setFollowed(item, false)) return
    items.value = items.value.filter(kept => kept.tmdb_id !== item.tmdb_id)
  }

  return { items, loading, failed, nextCursor, loadingMore, load, loadMore, remove }
}

import { onBeforeUnmount, ref, watch } from 'vue'
import { useNewsDrafts } from '@/composables/portal/useNewsDrafts'

/** Long enough not to write at every key, short enough to lose nothing that matters. */
const SAVE_DELAY_MS = 500

/**
 * Keeps what the news form holds while it is written, and gives it back when the form opens
 * again. `form`: the fields, as the server has them. `newsId`: the item edited, null for a new
 * one. `version`: when the server last saved it.
 */
export function useNewsDraft({ form, newsId, version }) {
  const drafts = useNewsDrafts()
  const opened = JSON.stringify(form)

  const found = ref(drafts.read(newsId))
  // A draft taken up again stays the draft of the version it was started on.
  let startedOn = found.value ? found.value.version : version
  const outdated = startedOn !== version
  const savedAt = ref(null)
  const refused = ref(false)
  let timer = null

  if (found.value) Object.assign(form, found.value.fields)
  // Nothing to lose of that: as the form opened, as it was published.
  let settled = JSON.stringify(form)

  function save() {
    timer = null
    if (JSON.stringify(form) === opened) {
      drafts.drop(newsId)
      savedAt.value = null
      refused.value = false
      return
    }
    const now = Date.now()
    refused.value = !drafts.keep(newsId, { fields: form, savedAt: now, version: startedOn })
    savedAt.value = refused.value ? null : now
  }

  /** What waits for its timer, or what the publication of another tab took away from this one. */
  function saveNow() {
    const waiting = timer !== null
    clearTimeout(timer)
    if (waiting || (JSON.stringify(form) !== settled && !drafts.read(newsId))) save()
  }

  // Published or thrown away in another tab, the very text this one holds is settled here too.
  function onStorage(event) {
    const now = JSON.stringify(form)
    if (JSON.stringify(drafts.removedElsewhere(newsId, event)?.fields) !== now) return
    settled = now
    savedAt.value = null
  }

  /** Published, or not wanted any more: nothing still waiting may write it again. */
  function forget() {
    clearTimeout(timer)
    timer = null
    drafts.drop(newsId)
    found.value = null
    savedAt.value = null
    startedOn = version
    settled = JSON.stringify(form)
  }

  function restart() {
    Object.assign(form, JSON.parse(opened))
    forget()
  }

  watch(form, () => {
    clearTimeout(timer)
    timer = setTimeout(save, SAVE_DELAY_MS)
  })

  window.addEventListener('storage', onStorage)
  // A page closed, or put aside on a phone, may never come back to its timer.
  window.addEventListener('pagehide', saveNow)
  document.addEventListener('visibilitychange', saveNow)
  onBeforeUnmount(() => {
    window.removeEventListener('storage', onStorage)
    window.removeEventListener('pagehide', saveNow)
    document.removeEventListener('visibilitychange', saveNow)
    saveNow()
  })

  return { found, outdated, savedAt, refused, forget, restart }
}
